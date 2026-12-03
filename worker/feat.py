"""Frame features for Loafing: MobileNetV3-small (ImageNet, BSD-3) via ONNX Runtime."""
import numpy as np, onnxruntime as ort
from PIL import Image
MEAN=np.array([0.485,0.456,0.406],np.float32);STD=np.array([0.229,0.224,0.225],np.float32)
def band(im):
    """Drop top/bottom 7.2% (old OSD rows), same band as the stills."""
    w,h=im.size;c=round(h*52/720);return im.crop((0,c,w,h-c))
class Feat:
    def __init__(s,path,threads=1):
        o=ort.SessionOptions();o.intra_op_num_threads=threads;o.inter_op_num_threads=1
        s.sess=ort.InferenceSession(path,o,providers=['CPUExecutionProvider'])
    def __call__(s,im):
        im=band(im.convert('RGB')).resize((224,224),Image.BILINEAR)
        a=(np.asarray(im,np.float32)/255-MEAN)/STD
        return s.sess.run(None,{'x':a.transpose(2,0,1)[None]})[0][0]
def saturation(im):
    return float(np.asarray(im.convert('RGB').resize((32,18)).convert('HSV'))[...,1].mean())
