import torch, torchvision, glob, json, time
from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn, FasterRCNN_MobileNet_V3_Large_FPN_Weights
from PIL import Image
w=FasterRCNN_MobileNet_V3_Large_FPN_Weights.DEFAULT
m=fasterrcnn_mobilenet_v3_large_fpn(weights=w, box_score_thresh=0.05).eval()
tf=w.transforms(); cats=w.meta['categories']
want={'dog','cat','bear','sheep','cow','horse','teddy bear'}
res={}
t=time.time()
torch.set_num_threads(4)
for f in sorted(glob.glob('corgi/*.jpg')):
    im=Image.open(f).convert('RGB')
    with torch.no_grad(): o=m([tf(im)])[0]
    hits=[(cats[l],round(float(s),3),[round(float(x)) for x in b]) for l,s,b in zip(o['labels'],o['scores'],o['boxes']) if cats[l] in want]
    res[f.split('/')[-1]]=hits[:5]
json.dump(res,open('det.json','w'))
print(len(res), round(time.time()-t,1),'s')
