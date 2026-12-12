-- =============================================================================
-- Partie C : transformations ensemblistes exécutées DANS PostgreSQL
-- (les données ne repassent pas par Python : c'est plus rapide et plus sûr)
-- Ordre : dimensions d'abord, faits ensuite.
-- =============================================================================

-- ----------------------------------------------------------------------------- dimensions
CREATE OR REPLACE FUNCTION etl.charger_dimensions()
RETURNS TABLE (dimension text, nb_lignes bigint) LANGUAGE plpgsql AS $$
DECLARE
    r record;
BEGIN
    -- Géographie et segments : clés stables de la source, mises à jour en place (type 1)
    INSERT INTO dw.dim_region (id_region, code_region, nom_region, chef_lieu, zone_climatique)
    SELECT id_region, code_region, nom_region, chef_lieu, zone_climatique FROM staging.regions
    ON CONFLICT (id_region) DO UPDATE SET code_region = EXCLUDED.code_region, nom_region = EXCLUDED.nom_region,
        chef_lieu = EXCLUDED.chef_lieu, zone_climatique = EXCLUDED.zone_climatique;

    INSERT INTO dw.dim_zone (id_zone, code_zone, quartier, commune, type_zone, latitude, longitude, id_region)
    SELECT id_zone, code_zone, quartier, commune, type_zone, latitude, longitude, id_region FROM staging.zones
    ON CONFLICT (id_zone) DO UPDATE SET quartier = EXCLUDED.quartier, commune = EXCLUDED.commune,
        type_zone = EXCLUDED.type_zone, latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude,
        id_region = EXCLUDED.id_region;

    INSERT INTO dw.dim_type_client (id_type_client, code_segment, libelle_segment, niveau_tension)
    SELECT id_type_client, code_segment, libelle, niveau_tension FROM staging.types_client
    ON CONFLICT (id_type_client) DO UPDATE SET libelle_segment = EXCLUDED.libelle_segment,
        niveau_tension = EXCLUDED.niveau_tension;

    -- Clients : clé de substitution générée, retrouvée par le code source
    INSERT INTO dw.dim_client (code_client, nom_client, id_type_client, id_zone_adresse, date_souscription)
    SELECT id_client, nom_client, id_type_client, id_zone, date_souscription FROM staging.clients
    ON CONFLICT (code_client) DO UPDATE SET nom_client = EXCLUDED.nom_client,
        id_type_client = EXCLUDED.id_type_client, id_zone_adresse = EXCLUDED.id_zone_adresse,
        date_souscription = EXCLUDED.date_souscription;

    -- Tarifs : SCD type 2, versions appliquées dans l'ordre chronologique.
    -- Seuls les changements postérieurs ou égaux à la version courante sont rejoués.
    FOR r IN
        SELECT s.* FROM staging.tarifs s
        LEFT JOIN dw.dim_tarif d ON d.code_tarif = s.code_tarif AND d.est_courant
        WHERE d.id_tarif IS NULL OR s.date_effet >= d.date_debut
        ORDER BY s.code_tarif, s.date_effet
    LOOP
        PERFORM dw.scd2_tarif(r.code_tarif, r.libelle, r.segment, r.prix_kwh_hp, r.prix_kwh_hc,
                              r.heure_debut_hc, r.heure_fin_hc, r.date_effet);
    END LOOP;

    -- Compteurs : SCD type 2 sur le statut, à partir de l'historique des statuts
    FOR r IN
        SELECT st.id_compteur, st.statut, st.date_effet, c.modele, c.type_raccordement,
               c.puissance_souscrite_kva, c.date_pose, cl.id_client
        FROM staging.compteurs_statuts st
        JOIN staging.compteurs c ON c.id_compteur = st.id_compteur
        JOIN dw.dim_client cl ON cl.code_client = c.id_client
        LEFT JOIN dw.dim_compteur d ON d.code_compteur = st.id_compteur AND d.est_courant
        WHERE d.id_compteur IS NULL OR st.date_effet >= d.date_debut
        ORDER BY st.id_compteur, st.date_effet
    LOOP
        PERFORM dw.scd2_compteur(r.id_compteur, r.id_client, r.modele, r.type_raccordement,
                                 r.puissance_souscrite_kva, r.date_pose, r.statut, r.date_effet);
    END LOOP;

    -- Météo horaire
    INSERT INTO dw.dim_meteo (ville, date_heure, temperature_c, humidite_pct, precipitations_mm, categorie)
    SELECT ville, horodatage, temperature_c, humidite_pct, precipitations_mm, categorie FROM staging.meteo
    ON CONFLICT (ville, date_heure) DO UPDATE SET temperature_c = EXCLUDED.temperature_c,
        humidite_pct = EXCLUDED.humidite_pct, precipitations_mm = EXCLUDED.precipitations_mm,
        categorie = EXCLUDED.categorie;

    -- Jours fériés
    PERFORM dw.marquer_ferie(date, libelle) FROM staging.jours_feries;

    RETURN QUERY
        SELECT 'dim_region', count(*) FROM dw.dim_region UNION ALL
        SELECT 'dim_zone', count(*) FROM dw.dim_zone UNION ALL
        SELECT 'dim_type_client', count(*) FROM dw.dim_type_client UNION ALL
        SELECT 'dim_client', count(*) FROM dw.dim_client UNION ALL
        SELECT 'dim_compteur (versions)', count(*) FROM dw.dim_compteur UNION ALL
        SELECT 'dim_tarif (versions)', count(*) FROM dw.dim_tarif UNION ALL
        SELECT 'dim_meteo', count(*) FROM dw.dim_meteo UNION ALL
        SELECT 'dim_date (jours fériés)', count(*) FROM dw.dim_date WHERE est_ferie;
END $$;

-- ----------------------------------------------------------------------------- faits de consommation
-- Recharge COMPLÈTEMENT la partition du mois : relancer un mois ne crée jamais de doublon.
CREATE OR REPLACE FUNCTION etl.charger_faits_mois(p_lot integer, p_mois date)
RETURNS TABLE (nb_source bigint, nb_inseres bigint, nb_orphelins bigint) LANGUAGE plpgsql AS $$
DECLARE
    partition text := dw.creer_partition_mois(p_mois);
    n_src bigint;
    n_ins bigint;
BEGIN
    EXECUTE format('TRUNCATE dw.%I', partition);
    SELECT count(*) INTO n_src FROM staging.mesures WHERE id_lot = p_lot;

    INSERT INTO dw.fait_consommation (id_date, id_temps, id_compteur, id_client, id_zone, id_tarif, id_meteo,
                                      horodatage, kwh, montant_estime, est_heure_pleine, tension_v, qualite, id_lot)
    SELECT to_char(m.horodatage, 'YYYYMMDD')::int,
           tp.id_temps,
           d.id_compteur,                                   -- version valable à la date (SCD2)
           d.id_client,
           sc.id_zone,
           t.id_tarif,                                      -- version du tarif valable à la date (SCD2)
           me.id_meteo,
           m.horodatage,
           m.kwh,
           round(m.kwh * CASE WHEN tp.est_heure_pleine THEN t.prix_kwh_hp ELSE t.prix_kwh_hc END, 2),
           tp.est_heure_pleine,
           m.tension,
           m.qualite,
           p_lot
    FROM staging.mesures m
    JOIN staging.compteurs sc ON sc.id_compteur = m.id_compteur
    JOIN dw.dim_temps tp ON tp.heure_debut = m.horodatage::time
    JOIN dw.dim_compteur d ON d.code_compteur = m.id_compteur
                          AND m.horodatage::date >= d.date_debut AND m.horodatage::date < d.date_fin
    JOIN dw.dim_tarif t ON t.code_tarif = sc.code_tarif
                       AND m.horodatage::date >= t.date_debut AND m.horodatage::date < t.date_fin
    JOIN dw.dim_zone z ON z.id_zone = sc.id_zone
    LEFT JOIN dw.dim_meteo me ON me.ville = z.commune AND me.date_heure = date_trunc('hour', m.horodatage)
    WHERE m.id_lot = p_lot;
    GET DIAGNOSTICS n_ins = ROW_COUNT;

    EXECUTE format('ANALYZE dw.%I', partition);
    RETURN QUERY SELECT n_src, n_ins, n_src - n_ins;
END $$;

-- ----------------------------------------------------------------------------- faits d'incidents
CREATE OR REPLACE FUNCTION etl.charger_incidents(p_lot integer)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
    n bigint;
BEGIN
    INSERT INTO dw.fait_incidents (id_incident, id_date_debut, id_temps_debut, id_compteur, id_client, id_zone,
                                   id_meteo, date_debut, date_fin, duree_minutes, nb_clients_impactes, statut,
                                   duree_estimee, type_incident, niveau_gravite, id_groupe, nb_compteurs_groupe, id_lot)
    SELECT i.id_incident, to_char(i.date_debut, 'YYYYMMDD')::int,
           (extract(hour FROM i.date_debut) * 2 + floor(extract(minute FROM i.date_debut) / 30))::smallint,
           d.id_compteur, d.id_client, i.id_zone, me.id_meteo, i.date_debut, i.date_fin,
           round(i.duree_min, 2), 1, i.statut, false, i.type_incident, i.niveau_gravite, i.id_groupe,
           i.nb_compteurs_groupe, p_lot
    FROM staging.incidents i
    JOIN dw.dim_compteur d ON d.code_compteur = i.id_compteur
                          AND i.date_debut::date >= d.date_debut AND i.date_debut::date < d.date_fin
    JOIN dw.dim_zone z ON z.id_zone = i.id_zone
    LEFT JOIN dw.dim_meteo me ON me.ville = z.commune AND me.date_heure = date_trunc('hour', i.date_debut)
    WHERE i.id_lot = p_lot
    ON CONFLICT (id_incident) DO UPDATE SET date_fin = EXCLUDED.date_fin, duree_minutes = EXCLUDED.duree_minutes,
        statut = EXCLUDED.statut, duree_estimee = false, niveau_gravite = EXCLUDED.niveau_gravite,
        nb_compteurs_groupe = EXCLUDED.nb_compteurs_groupe, id_lot = EXCLUDED.id_lot;
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;

-- Incidents sans retour de tension (retour perdu) : on ESTIME la fin à la première demi-heure
-- où la tension mesurée redevient normale (au plus 24 h après le début). Ces durées sont
-- marquées duree_estimee = true pour rester identifiables dans les analyses.
CREATE OR REPLACE FUNCTION etl.estimer_durees_incidents()
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
    n bigint;
BEGIN
    UPDATE dw.fait_incidents fi
       SET date_fin = e.fin, duree_minutes = round(extract(epoch FROM e.fin - fi.date_debut) / 60, 2),
           duree_estimee = true
      FROM (
        SELECT fi2.id_incident,
               (SELECT min(f.horodatage)
                  FROM dw.fait_consommation f
                 WHERE f.id_compteur IN (SELECT v.id_compteur FROM dw.dim_compteur v
                                          WHERE v.code_compteur = c.code_compteur)
                   AND f.id_date BETWEEN to_char(fi2.date_debut, 'YYYYMMDD')::int
                                     AND to_char(fi2.date_debut + interval '1 day', 'YYYYMMDD')::int
                   AND f.horodatage > fi2.date_debut
                   AND f.horodatage <= fi2.date_debut + interval '24 hours'
                   AND f.tension_v > 0) AS fin
          FROM dw.fait_incidents fi2
          JOIN dw.dim_compteur c ON c.id_compteur = fi2.id_compteur
         WHERE fi2.date_fin IS NULL
      ) e
     WHERE fi.id_incident = e.id_incident AND e.fin IS NOT NULL;
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;
