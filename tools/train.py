import json,numpy as np,sys
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score,StratifiedKFold,GroupKFold,cross_val_predict
sys.path.insert(0,'.');from feat import Feat,saturation
L=json.load(open('/mnt/user-data/outputs/labels-v1.json'))['labels'];ks=sorted(L);F=Feat('feat.onnx',4)
X=np.array([F(Image.open('/tmp/cf/corgi/'+k)) for k in ks]);y=np.array([L[k] for k in ks])
c=LogisticRegression(C=0.5,max_iter=5000)
print('inbed cv',cross_val_score(c,X,y,cv=StratifiedKFold(10,shuffle=True,random_state=0)).mean());c.fit(X,y)
mom=json.load(open('/tmp/cf/moments.json'))
G={'curl':[0,1,4,5,7,8,9,14,15,19,23,25,28,32,34,37,51,53,62,64,66,69,70,3,39,40,42,52,55,56,61],
 'upright':[6,18,29,41,58,71,10,12,17,21,24,33,43,49,63,65,67,68,60],
 'stretched':[2,16,20,22,26,30,35,38,44,45,46,54,59,72,74,11,13,27,36,48,50,57]}
CL=list(G);lab={i:CL.index(k) for k,v in G.items() for i in v}
idx,py,grp=[],[],[]
for mi,m in enumerate(mom):
  if mi in lab:
    for f in m:
      if y[f]==1: idx.append(f);py.append(lab[mi]);grp.append(mi)
Xp=X[idx];py=np.array(py);grp=np.array(grp)
p=LogisticRegression(C=0.1,max_iter=5000,class_weight='balanced')
P=cross_val_predict(p,Xp,py,groups=grp,cv=GroupKFold(8),method='predict_proba');pr=P.argmax(1);cf=P.max(1)
for t in [0,0.6,0.7]: s=cf>=t;print('pose @',t,round((pr[s]==py[s]).mean(),2),'cov',round(s.mean(),2))
p.fit(Xp,py)
# similarity between consecutive in-bed frames: same moment vs boundary
Xn=X/np.linalg.norm(X,axis=1,keepdims=True);same=[];diff=[]
mid={f:mi for mi,m in enumerate(mom) for f in m}
for i in range(len(ks)-1):
  if y[i]==1 and y[i+1]==1 and i in mid and i+1 in mid:
    (same if mid[i]==mid[i+1] else diff).append(float(Xn[i]@Xn[i+1]))
print('sim same',np.percentile(same,[5,25,50]).round(3),'diff',np.percentile(diff,[50,75,95]).round(3) if diff else None)
json.dump({'version':2,'features':'mobilenet_v3_small IMAGENET1K_V1, 576-d, band crop 7.2% top/bottom, squash 224',
 'inbed':{'coef':c.coef_[0].round(6).tolist(),'intercept':float(c.intercept_[0])},
 'pose':{'classes':CL,'coef':p.coef_.round(6).tolist(),'intercept':p.intercept_.round(6).tolist(),'min_conf':0.6},
 'night_sat_max':12},open('probes.json','w'))
