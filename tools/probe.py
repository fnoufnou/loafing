import torch, torchvision, json, numpy as np, glob
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights
from PIL import Image
sc=json.load(open('score.json')); ks=sorted(sc); idx={k:i for i,k in enumerate(ks)}
empty_extra={435,520,524,525,539}
y=np.array([0 if (sc[k]==0 or idx[k] in empty_extra) else 1 for k in ks])
w=MobileNet_V3_Small_Weights.DEFAULT; m=mobilenet_v3_small(weights=w).eval(); tf=w.transforms()
m.classifier=torch.nn.Identity()
X=[]
with torch.no_grad():
    for k in ks:
        im=Image.open('corgi/'+k).convert('RGB')
        X.append(m(tf(im).unsqueeze(0))[0].numpy())
X=np.array(X); np.save('X.npy',X); np.save('y.npy',y)
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_predict
p=cross_val_predict(LogisticRegression(max_iter=3000,C=0.5),X,y,cv=10,method='predict_proba')[:,1]
pred=(p>0.5).astype(int)
print('n',len(y),'occupied',y.sum(),'acc',(pred==y).mean())
print('errors',[(idx[k],int(y[i]),round(float(p[i]),2)) for i,k in enumerate(ks) if pred[i]!=y[i]])
