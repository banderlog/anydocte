```bash
# change version in pyproject.toml
nix-build docker_full.nix
sudo docker load < result
# 3b.. is id of image which name was spilled after command above
sudo docker tag 3b02968a337f banderlog013/anydocte:0.4.1-full
sudo docker tag banderlog013/anydocte:0.4.1-full banderlog013/anydocte:latest

nix-build docker_slim.nix
sudo docker load < result
# a7.. is id of image which name was spilled after command above
sudo docker tag a7a536bf50d4 banderlog013/anydocte:0.4.1-slim

# If you already logined to dockerhub from this machine
sudo docker push banderlog013/anydocte:0.4.1-slim
sudo docker push banderlog013/anydocte:0.4.1-full
sudo docker push banderlog013/anydocte:latest
```
