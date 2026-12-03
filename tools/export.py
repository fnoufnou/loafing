import torch,torchvision
m=torchvision.models.mobilenet_v3_small(weights='IMAGENET1K_V1');m.classifier=torch.nn.Identity();m.eval()
x=torch.randn(1,3,224,224)
torch.onnx.export(m,x,'feat.onnx',input_names=['x'],output_names=['f'],dynamic_axes={'x':{0:'n'},'f':{0:'n'}},opset_version=17,dynamo=False)
