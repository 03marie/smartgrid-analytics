-- =============================================================================
-- 04 : dimensions à évolution lente (SCD type 2)
--
-- Principe : on ne modifie JAMAIS une version passée. Un changement d'un attribut
-- suivi (statut du compteur, prix du tarif) :
--   1. ferme la version courante : date_fin = date d'effet, est_courant = false ;
--   2. insère une nouvelle version : date_debut = date d'effet, date_fin = 9999-12-31,
--      est_courant = true, avec une NOUVELLE clé de substitution.
-- Les faits pointent vers la version valable à leur date : une mesure de juin 2025
-- reste valorisée au prix de juin même après la hausse du 1er juillet.
-- Les attributs non suivis (modèle, puissance...) sont simplement corrigés (type 1).
-- =============================================================================
SET search_path = dw, public;

CREATE OR REPLACE FUNCTION dw.scd2_compteur(
    p_code varchar, p_id_client integer, p_modele varchar, p_raccordement varchar,
    p_puissance smallint, p_date_pose date, p_statut varchar, p_date_effet date)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v dw.dim_compteur%ROWTYPE;
    nouvel_id integer;
BEGIN
    SELECT * INTO v FROM dw.dim_compteur WHERE code_compteur = p_code AND est_courant FOR UPDATE;

    IF NOT FOUND THEN                                     -- premier chargement du compteur
        INSERT INTO dw.dim_compteur (code_compteur, id_client, modele, type_raccordement, puissance_souscrite_kva,
                                     date_pose, statut, date_debut)
        VALUES (p_code, p_id_client, p_modele, p_raccordement, p_puissance, p_date_pose, p_statut, p_date_effet)
        RETURNING id_compteur INTO nouvel_id;
        RETURN nouvel_id;
    END IF;

    IF p_date_effet < v.date_debut THEN
        RAISE EXCEPTION 'Changement antérieur à la version courante pour % (% < %) : rejouer l''historique dans l''ordre',
                        p_code, p_date_effet, v.date_debut;
    END IF;

    -- Attributs non historisés (type 1) : corrigés sur la version courante
    UPDATE dw.dim_compteur
       SET id_client = p_id_client, modele = p_modele, type_raccordement = p_raccordement,
           puissance_souscrite_kva = p_puissance, date_pose = p_date_pose
     WHERE id_compteur = v.id_compteur
       AND (id_client, modele, type_raccordement, puissance_souscrite_kva, date_pose)
           IS DISTINCT FROM (p_id_client, p_modele, p_raccordement, p_puissance, p_date_pose);

    IF v.statut = p_statut THEN                           -- rien à historiser
        RETURN v.id_compteur;
    END IF;

    IF p_date_effet = v.date_debut THEN                   -- correction le jour même : pas de nouvelle version
        UPDATE dw.dim_compteur SET statut = p_statut WHERE id_compteur = v.id_compteur;
        RETURN v.id_compteur;
    END IF;

    UPDATE dw.dim_compteur SET date_fin = p_date_effet, est_courant = false WHERE id_compteur = v.id_compteur;
    INSERT INTO dw.dim_compteur (code_compteur, id_client, modele, type_raccordement, puissance_souscrite_kva,
                                 date_pose, statut, date_debut)
    VALUES (p_code, p_id_client, p_modele, p_raccordement, p_puissance, p_date_pose, p_statut, p_date_effet)
    RETURNING id_compteur INTO nouvel_id;
    RETURN nouvel_id;
END $$;
COMMENT ON FUNCTION dw.scd2_compteur IS 'Applique un état du compteur à une date d''effet (SCD2 sur le statut)';

CREATE OR REPLACE FUNCTION dw.scd2_tarif(
    p_code varchar, p_libelle varchar, p_segment varchar, p_hp numeric, p_hc numeric,
    p_debut_hc time, p_fin_hc time, p_date_effet date)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v dw.dim_tarif%ROWTYPE;
    nouvel_id integer;
BEGIN
    SELECT * INTO v FROM dw.dim_tarif WHERE code_tarif = p_code AND est_courant FOR UPDATE;
    IF NOT FOUND THEN
        INSERT INTO dw.dim_tarif (code_tarif, libelle_tarif, segment, prix_kwh_hp, prix_kwh_hc, heure_debut_hc,
                                  heure_fin_hc, date_effet, date_debut)
        VALUES (p_code, p_libelle, p_segment, p_hp, p_hc, p_debut_hc, p_fin_hc, p_date_effet, p_date_effet)
        RETURNING id_tarif INTO nouvel_id;
        RETURN nouvel_id;
    END IF;
    IF p_date_effet < v.date_debut THEN
        RAISE EXCEPTION 'Tarif % : date d''effet % antérieure à la version courante (%)', p_code, p_date_effet, v.date_debut;
    END IF;
    IF (v.prix_kwh_hp, v.prix_kwh_hc, v.heure_debut_hc, v.heure_fin_hc) = (p_hp, p_hc, p_debut_hc, p_fin_hc) THEN
        UPDATE dw.dim_tarif SET libelle_tarif = p_libelle WHERE id_tarif = v.id_tarif AND libelle_tarif <> p_libelle;
        RETURN v.id_tarif;
    END IF;
    UPDATE dw.dim_tarif SET date_fin = p_date_effet, est_courant = false WHERE id_tarif = v.id_tarif;
    INSERT INTO dw.dim_tarif (code_tarif, libelle_tarif, segment, prix_kwh_hp, prix_kwh_hc, heure_debut_hc,
                              heure_fin_hc, date_effet, date_debut)
    VALUES (p_code, p_libelle, p_segment, p_hp, p_hc, p_debut_hc, p_fin_hc, p_date_effet, p_date_effet)
    RETURNING id_tarif INTO nouvel_id;
    RETURN nouvel_id;
END $$;
COMMENT ON FUNCTION dw.scd2_tarif IS 'Applique une grille tarifaire à sa date d''effet (SCD2 sur les prix)';

-- Recherche de la version valable à un instant donné (usage ponctuel ; l'ETL fait la même
-- jointure en masse : code = code AND date >= date_debut AND date < date_fin)
CREATE OR REPLACE FUNCTION dw.version_compteur(p_code varchar, p_instant timestamp)
RETURNS integer LANGUAGE sql STABLE AS $$
    SELECT id_compteur FROM dw.dim_compteur
    WHERE code_compteur = p_code AND p_instant::date >= date_debut AND p_instant::date < date_fin;
$$;

CREATE OR REPLACE FUNCTION dw.version_tarif(p_code varchar, p_instant timestamp)
RETURNS integer LANGUAGE sql STABLE AS $$
    SELECT id_tarif FROM dw.dim_tarif
    WHERE code_tarif = p_code AND p_instant::date >= date_debut AND p_instant::date < date_fin;
$$;
