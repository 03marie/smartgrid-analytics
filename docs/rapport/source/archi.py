import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
fig,ax=plt.subplots(figsize=(10,4.6),dpi=200); ax.set_xlim(0,100); ax.set_ylim(0,48); ax.axis('off')
NAVY='#1F2A37'; ACC='#2563EB'
def box(x,y,w,h,title,sub,fc):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.4,rounding_size=1.2",fc=fc,ec='#9CA3AF',lw=0.8))
    ax.text(x+w/2,y+h*0.66,title,ha='center',va='center',fontsize=9.5,weight='bold',color=NAVY)
    ax.text(x+w/2,y+h*0.3,sub,ha='center',va='center',fontsize=7.2,color='#374151')
def arrow(x1,y1,x2,y2,c='#6B7280'):
    ax.annotate('',xy=(x2,y2),xytext=(x1,y1),arrowprops=dict(arrowstyle='-|>',color=c,lw=1.3))
ax.add_patch(FancyBboxPatch((0,30),100,17,boxstyle="round,pad=0,rounding_size=1",fc='#FFF7ED',ec='none'))
ax.add_patch(FancyBboxPatch((0,0),100,28,boxstyle="round,pad=0,rounding_size=1",fc='#EFF6FF',ec='none'))
ax.text(1,45,'CIRCUIT TEMPS RÉEL (à la seconde)',fontsize=8,weight='bold',color='#C2410C')
ax.text(1,1.2,'CIRCUIT DÉCISIONNEL (par lots, chaque mois)',fontsize=8,weight='bold',color=ACC)
W=16; H=10; ys=32.5
box(2,ys,W,H,'Compteurs','simulateur,\n2 000 compteurs','#E0E7FF')
box(22,ys,W,H,'Kafka','4 topics,\nclé = compteur','#FEF3C7')
box(42,ys,W,H,'Moteur de règles','coupures, chutes,\nsurconsommation','#FFEDD5')
box(62,ys,W,H,'Redis','état courant, TTL,\nclassements','#FEE2E2')
box(82,ys,W,H,"Service d'alertes",'console, SMS simulé,\nacquittement','#FEE2E2')
yb=13
box(22,yb,W,H,'Cassandra','historique : 8 tables\n51 M de mesures','#DBEAFE')
box(42,yb,W,H,'ETL Python','staging, nettoyage,\ncontrôles qualité','#DCFCE7')
box(62,yb,W,H,'PostgreSQL','entrepôt en flocon,\ndatamarts, OLAP','#DBEAFE')
box(82,yb,W,H,'Power BI','4 pages + descente,\n45 mesures DAX','#FDE68A')
box(42,3.2,W,6.3,'Référentiels CSV','clients, tarifs, météo','#E5E7EB')
for x in (18.8,38.8,58.8,78.8): arrow(x,ys+H/2,x+2.6,ys+H/2)
for x in (38.8,58.8,78.8): arrow(x,yb+H/2,x+2.6,yb+H/2)
arrow(30,ys-0.6,30,yb+H+0.6,'#2563EB'); ax.text(31,27.3,'historisation',fontsize=7,color=ACC,style='italic')
arrow(50,9.9,50,yb-0.6)
plt.savefig('img/architecture.png',bbox_inches='tight',facecolor='white')
