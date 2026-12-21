$ErrorActionPreference = 'Stop'
$env:HF_HUB_OFFLINE = '1'
$python = '.venv-train/Scripts/python.exe'
if (!(Test-Path $python)) {
    py -3.12 -m venv .venv-train
    if ($LASTEXITCODE) { throw 'venv creation failed' }
}
& $python -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130
if ($LASTEXITCODE) { throw 'CUDA torch installation failed' }
& $python -m pip install -U -r train/requirements.txt
if ($LASTEXITCODE) { throw 'Unsloth installation failed' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Dependency check failed' }
& $python -m pip freeze | Select-String '^(unsloth|unsloth[_-]zoo|transformers|torch|gguf)=='
& $python -c "import unsloth, torch; print(torch.cuda.get_device_name(0), torch.cuda.is_bf16_supported())"
if ($LASTEXITCODE) { throw 'CUDA import check failed' }
