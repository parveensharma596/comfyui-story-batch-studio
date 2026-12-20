param(
    [string]$ComfyModelsRoot = "E:\ComfyUI\models",
    [string]$RepoDir = "D:\AI_Studios\ComfyUI_Batch_GUI"
)

$ErrorActionPreference = "Stop"

# Full catalog: Category | Display Name | Filename | Target Subfolder | HF Repo ID | HF File Path
$ModelCatalog = @(
    # --- T2I (Text-to-Image) ---
    [PSCustomObject]@{ Category="T2I"; Name="Z-Image Turbo (Q4_K_M GGUF)"; File="z_image_turbo-Q4_K_M.gguf"; Subdir="diffusion_models"; Repo="jayn7/Z-Image-Turbo-GGUF"; RemoteFile="z_image_turbo-Q4_K_M.gguf" }
    [PSCustomObject]@{ Category="T2I"; Name="RealVisXL V5.0 Lightning (fp16)"; File="RealVisXL_V5.0_Lightning_fp16.safetensors"; Subdir="checkpoints"; Repo="SG161222/RealVisXL_V5.0_Lightning"; RemoteFile="RealVisXL_V5.0_Lightning_fp16.safetensors" }
    [PSCustomObject]@{ Category="T2I"; Name="Juggernaut XL v9 (RunDiffusionPhoto v2)"; File="Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors"; Subdir="checkpoints"; Repo="RunDiffusion/Juggernaut-XL-v9"; RemoteFile="Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors" }

    # --- I2V / T2V (Video) ---
    [PSCustomObject]@{ Category="I2V/T2V"; Name="Wan 2.2 TI2V 5B (Q4_K_M GGUF)"; File="Wan2.2-TI2V-5B-Q4_K_M.gguf"; Subdir="diffusion_models"; Repo="QuantStack/Wan2.2-TI2V-5B-GGUF"; RemoteFile="Wan2.2-TI2V-5B-Q4_K_M.gguf" }
    [PSCustomObject]@{ Category="T2V"; Name="Wan 2.1 T2V 1.3B (fp8)"; File="Wan2_1-T2V-1_3B_fp8_e4m3fn.safetensors"; Subdir="diffusion_models"; Repo="Comfy-Org/Wan_2.1_ComfyUI_repackaged"; RemoteFile="split_files/diffusion_models/wan2.1_t2v_1.3B_fp8_e4m3fn.safetensors" }

    # --- Text Encoders ---
    [PSCustomObject]@{ Category="Encoder"; Name="Qwen3-4B (Q4_K_M GGUF for Z-Image)"; File="Qwen3-4B-Q4_K_M.gguf"; Subdir="text_encoders"; Repo="Qwen/Qwen3-4B-GGUF"; RemoteFile="Qwen3-4B-Q4_K_M.gguf" }
    [PSCustomObject]@{ Category="Encoder"; Name="UMT5-XXL Encoder (Q3_K_M GGUF for Wan)"; File="umt5-xxl-encoder-Q3_K_M.gguf"; Subdir="text_encoders"; Repo="city96/umt5-xxl-encoder-gguf"; RemoteFile="umt5-xxl-encoder-Q3_K_M.gguf" }

    # --- VAEs & Upscalers ---
    [PSCustomObject]@{ Category="VAE"; Name="Wan 2.2 VAE"; File="wan2.2_vae.safetensors"; Subdir="vae"; Repo="Comfy-Org/Wan_2.2_ComfyUI_Repackaged"; RemoteFile="split_files/vae/wan2.2_vae.safetensors" }
    [PSCustomObject]@{ Category="VAE"; Name="Wan 2.1 VAE"; File="wan_2.1_vae.safetensors"; Subdir="vae"; Repo="Comfy-Org/Wan_2.1_ComfyUI_repackaged"; RemoteFile="split_files/vae/wan_2.1_vae.safetensors" }
    [PSCustomObject]@{ Category="VAE"; Name="Flux/Z-Image AE VAE"; File="ae.safetensors"; Subdir="vae"; Repo="Comfy-Org/z_image_turbo"; RemoteFile="split_files/vae/ae.safetensors" }
    [PSCustomObject]@{ Category="Upscaler"; Name="4x-UltraSharp"; File="4x-UltraSharp.pth"; Subdir="upscale_models"; Repo="Kim2091/UltraSharp"; RemoteFile="4x-UltraSharp.pth" }
)

Write-Host "=== ComfyUI Studio New-PC Setup ===" -ForegroundColor Cyan

# Ensure Python/hf CLI check
$hfExe = Get-Command hf -ErrorAction SilentlyContinue

# Build Windows Forms Checkbox Dialog
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = "ComfyUI Studio - Select Models to Download"
$form.Size = New-Object System.Drawing.Size(700, 480)
$form.StartPosition = "CenterScreen"

$lbl = New-Object System.Windows.Forms.Label
$lbl.Text = "Tick the T2I / I2V / T2V models, Encoders, and VAEs to download into:`n$ComfyModelsRoot"
$lbl.Size = New-Object System.Drawing.Size(660, 40)
$lbl.Location = New-Object System.Drawing.Point(15, 12)
$form.Controls.Add($lbl)

$clb = New-Object System.Windows.Forms.CheckedListBox
$clb.Location = New-Object System.Drawing.Point(15, 60)
$clb.Size = New-Object System.Drawing.Size(650, 315)
$clb.CheckOnClick = $true

foreach ($item in $ModelCatalog) {
    $dest = Join-Path (Join-Path $ComfyModelsRoot $item.Subdir) $item.File
    $status = if (Test-Path $dest) { "[Installed]" } else { "[Missing]" }
    $label = "[$($item.Category)] $($item.Name)  -->  $($item.Subdir)\  $status"
    $idx = $clb.Items.Add($label)
    if ($status -eq "[Missing]") {
        $clb.SetItemChecked($idx, $false)
    }
}
$form.Controls.Add($clb)

$btnAll = New-Object System.Windows.Forms.Button
$btnAll.Text = "Tick All Missing"
$btnAll.Location = New-Object System.Drawing.Point(15, 390)
$btnAll.Size = New-Object System.Drawing.Size(130, 35)
$btnAll.Add_Click({
    for ($i = 0; $i -lt $ModelCatalog.Count; $i++) {
        $dest = Join-Path (Join-Path $ComfyModelsRoot $ModelCatalog[$i].Subdir) $ModelCatalog[$i].File
        if (-not (Test-Path $dest)) { $clb.SetItemChecked($i, $true) }
    }
})
$form.Controls.Add($btnAll)

$btnDl = New-Object System.Windows.Forms.Button
$btnDl.Text = "Download Selected"
$btnDl.Location = New-Object System.Drawing.Point(385, 390)
$btnDl.Size = New-Object System.Drawing.Size(145, 35)
$btnDl.DialogResult = [System.Windows.Forms.DialogResult]::OK
$form.Controls.Add($btnDl)

$btnSkip = New-Object System.Windows.Forms.Button
$btnSkip.Text = "Skip / Close"
$btnSkip.Location = New-Object System.Drawing.Point(540, 390)
$btnSkip.Size = New-Object System.Drawing.Size(125, 35)
$btnSkip.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
$form.Controls.Add($btnSkip)

$result = $form.ShowDialog()

if ($result -eq [System.Windows.Forms.DialogResult]::OK) {
    foreach ($idx in $clb.CheckedIndices) {
        $m = $ModelCatalog[$idx]
        $targetDir = Join-Path $ComfyModelsRoot $m.Subdir
        New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
        $dest = Join-Path $targetDir $m.File

        if (Test-Path $dest) {
            Write-Host "[SKIP] Already exists: $dest" -ForegroundColor Green
            continue
        }

        Write-Host "`n[DL] $($m.Name) -> $dest" -ForegroundColor Yellow
        if ($hfExe) {
            & hf download $m.Repo $m.RemoteFile --local-dir $targetDir
        } else {
            $url = "https://huggingface.co/$($m.Repo)/resolve/main/$($m.RemoteFile)"
            Write-Host "  (hf.exe not found, downloading via direct URL...)" -ForegroundColor DarkGray
            Invoke-WebRequest -Uri $url -OutFile $dest
        }
    }
    Write-Host "`nDone! Restart ComfyUI to index the newly placed models." -ForegroundColor Green
} else {
    Write-Host "Model download skipped by user." -ForegroundColor DarkGray
}