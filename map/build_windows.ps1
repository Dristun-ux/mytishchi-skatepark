<#
.SYNOPSIS
  Builds the Mytishchi skatepark map for ReSkate (skate.) with ReSkate Studio's command line.

.DESCRIPTION
  Stops at the first failed step and keeps a full log. Every run writes into its own folder
  map\build\win-<date-time>\ :
     log.txt               everything printed by the tools
     stage\                map built alone by "reskate_cli compile-map" (map.json, meshes, collision, report)
     project\              the Studio project (mod source) made by "new-project" + "import map"
     out\                  the built mod folder ("reskate_cli build")
     <Title>.zip           package of the build (--package), e.g. Mytishchi_CPKiO_Skatepark.zip
     summary.json          versions, steps, checksums and conversion-report findings
  Nothing is installed into the game unless -Install is given. An install is undone with
     reskate_cli undo-install "<game folder>"

.PARAMETER Studio   Folder with reskate_cli.exe (ReSkate Studio). Searched in usual places if empty.
.PARAMETER Game     skate. folder (the one with Skate.exe). Searched in usual Steam folders if empty.
.PARAMETER Blender  blender.exe used by Studio for .blend scenes. Searched if empty.
.PARAMETER Mini     Build the small chain test scene map\MytishchiMini.blend instead of the full map.
.PARAMETER Install  Install the built mod into <game>\Mods (close skate. first).
.PARAMETER Regenerate  Rebuild map\Mytishchi.blend from the sources first (needs Python 3.13: py -3.13).
.PARAMETER SkipStage   Skip the stand-alone compile-map step.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File map\build_windows.ps1 -Studio "C:\Tools\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate" -Mini
  powershell -ExecutionPolicy Bypass -File map\build_windows.ps1 -Studio "C:\Tools\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate"
  powershell -ExecutionPolicy Bypass -File map\build_windows.ps1 -Studio "C:\Tools\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate" -Install
#>
param(
  [string]$Studio = "",
  [string]$Game = "",
  [string]$Blender = "",
  [switch]$Mini,
  [switch]$Install,
  [switch]$Regenerate,
  [switch]$SkipStage
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2

$MapDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $MapDir
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Work = Join-Path $MapDir ("build\win-" + $Stamp + ($(if ($Mini) { "-mini" } else { "" })))
New-Item -ItemType Directory -Force -Path $Work | Out-Null
$Log = Join-Path $Work "log.txt"
$Summary = [ordered]@{ started = (Get-Date).ToString("s"); work = $Work; steps = @() }

function Say([string]$t) { $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $t; Write-Host $line; Add-Content -Path $Log -Value $line -Encoding UTF8 }
function Fail([string]$t) {
  Say ("ОШИБКА / ERROR: " + $t)
  $Summary.result = "failed: " + $t
  $Summary | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $Work "summary.json") -Encoding UTF8
  Write-Host ("Журнал / log: " + $Log)
  exit 1
}
function Run([string]$name, [string]$exe, [string[]]$argv, [switch]$AllowFail) {
  Say ("> " + $name + ": " + $exe + " " + ($argv -join " "))
  $out = & $exe @argv 2>&1 | ForEach-Object { "$_" }
  $code = $LASTEXITCODE
  $out | Add-Content -Path $Log -Encoding UTF8
  $out | Select-Object -Last 25 | ForEach-Object { Write-Host ("    " + $_) }
  $Summary.steps += [ordered]@{ step = $name; exit = $code }
  if ($code -ne 0 -and -not $AllowFail) { Fail ("шаг '" + $name + "' завершился с кодом " + $code + " (полный вывод в log.txt)") }
  return ,$out
}

Say ("Mytishchi skatepark build, repository " + $Root)

# ---------------------------------------------------------------- tools
function Find-First([string[]]$cands) { foreach ($c in $cands) { if ($c -and (Test-Path -LiteralPath $c -ErrorAction SilentlyContinue)) { return (Resolve-Path -LiteralPath $c).Path } }; return $null }

$cliCands = @()
if ($Studio) { $cliCands += [System.IO.Path]::Combine($Studio, "reskate_cli.exe") }
$cmd = Get-Command reskate_cli.exe -ErrorAction SilentlyContinue
if ($cmd) { $cliCands += $cmd.Source }
$cliCands += @("$env:LOCALAPPDATA\Programs\ReSkate Studio\reskate_cli.exe", "$env:ProgramFiles\ReSkate Studio\reskate_cli.exe",
               "$env:USERPROFILE\Desktop\ReSkate Studio\reskate_cli.exe", "$env:USERPROFILE\Downloads\ReSkate Studio\reskate_cli.exe")
$Cli = Find-First $cliCands
if (-not $Cli) { Fail "reskate_cli.exe не найден. Укажите папку ReSkate Studio: -Studio ""C:\...\ReSkate Studio""" }
Say ("reskate_cli: " + $Cli)

$gameCands = @()
if ($Game) { $gameCands += $Game }
foreach ($lib in @("${env:ProgramFiles(x86)}\Steam\steamapps\common", "C:\SteamLibrary\steamapps\common", "D:\SteamLibrary\steamapps\common", "E:\SteamLibrary\steamapps\common")) {
  $gameCands += ($lib + "\skate"); $gameCands += ($lib + "\skate.")
}
$GameDir = $null
foreach ($g in $gameCands) { if ($g -and (Test-Path -LiteralPath ([System.IO.Path]::Combine($g, "Skate.exe")) -ErrorAction SilentlyContinue)) { $GameDir = (Resolve-Path $g).Path; break } }
if (-not $GameDir) { Fail "Папка игры со Skate.exe не найдена. Укажите -Game ""D:\...\skate""" }
Say ("game: " + $GameDir)
$exeInfo = Get-Item (Join-Path $GameDir "Skate.exe")
$Summary.game = [ordered]@{ folder = $GameDir; skate_exe_version = $exeInfo.VersionInfo.FileVersion; skate_exe_bytes = $exeInfo.Length;
                            reskate_launcher = (Test-Path (Join-Path $GameDir "ReSkateLauncher.exe")) }
$rsLog = Join-Path $GameDir "logs\ReSkate.log"
if (Test-Path $rsLog) { $Summary.game.reskate_log_tail = @(Get-Content $rsLog -Tail 5) }

$blCands = @()
if ($Blender) { $blCands += $Blender }
$cmdB = Get-Command blender.exe -ErrorAction SilentlyContinue
if ($cmdB) { $blCands += $cmdB.Source }
$bf = "$env:ProgramFiles\Blender Foundation"
if (Test-Path -LiteralPath $bf -ErrorAction SilentlyContinue) { Get-ChildItem $bf -Directory | Sort-Object Name -Descending | ForEach-Object { $blCands += [System.IO.Path]::Combine($_.FullName, "blender.exe") } }
$BlenderExe = Find-First $blCands
if (-not $BlenderExe) { Fail "blender.exe не найден. Укажите -Blender ""C:\...\blender.exe""" }
$bv = (& $BlenderExe --version 2>&1 | Select-Object -First 1)
Say ("blender: " + $BlenderExe + " (" + $bv + ")")
$Summary.tools = [ordered]@{ reskate_cli = $Cli; reskate_cli_bytes = (Get-Item $Cli).Length;
                             reskate_cli_version = (Get-Item $Cli).VersionInfo.FileVersion; blender = $BlenderExe; blender_version = "$bv" }
$addon = Get-ChildItem "$env:APPDATA\Blender Foundation\Blender" -Recurse -Filter "__init__.py" -ErrorAction SilentlyContinue |
         Where-Object { $_.FullName -match "reskate|sk8_map" } | Select-Object -First 3 | ForEach-Object { $_.FullName }
$Summary.tools.blender_addon_files = @($addon)
Say ("blender add-on files: " + (@($addon) -join "; "))

# ---------------------------------------------------------------- scene
if ($Regenerate) {
  $py = Get-Command py -ErrorAction SilentlyContinue
  if (-not $py) { Fail "Для -Regenerate нужен Python 3.13 (py launcher)" }
  $venv = Join-Path $MapDir "build\venv-win"
  if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { Run "venv" "py" @("-3.13", "-m", "venv", $venv) | Out-Null }
  $vpy = Join-Path $venv "Scripts\python.exe"
  Run "pip install" $vpy @("-m", "pip", "install", "-r", (Join-Path $MapDir "requirements.txt")) | Out-Null
  Run "generate scene" $vpy @((Join-Path $MapDir "generator\build_scene.py")) | Out-Null
  Run "generate mini scene" $vpy @((Join-Path $MapDir "generator\build_mini.py")) | Out-Null
}
if ($Mini) { $Scene = Join-Path $MapDir "MytishchiMini.blend"; $MapName = "Mytishchi Mini Test"; $MapId = "mytishchi_mini"; $Title = "Mytishchi Mini Test" }
else       { $Scene = Join-Path $MapDir "Mytishchi.blend";     $MapName = "Mytishchi CPKiO";     $MapId = "mytishchi_cpkio"; $Title = "Mytishchi CPKiO Skatepark" }
if (-not (Test-Path $Scene)) { Fail ("нет сцены " + $Scene) }
$Summary.scene = [ordered]@{ file = $Scene; sha256 = (Get-FileHash $Scene -Algorithm SHA256).Hash; map_name = $MapName; map_id = $MapId }
Say ("scene: " + $Scene)

# ---------------------------------------------------------------- 1. stand-alone export (map folder)
if (-not $SkipStage) {
  Run "compile-map options" $Cli @("compile-map") -AllowFail | Out-Null
  $Stage = Join-Path $Work "stage"
  New-Item -ItemType Directory -Force -Path $Stage | Out-Null
  Run "compile-map" $Cli @("compile-map", $GameDir, $Scene, $Stage) -AllowFail | Out-Null
  $reports = Get-ChildItem $Work -Recurse -Filter "conversion-report.json" -ErrorAction SilentlyContinue
  foreach ($r in $reports) {
    Say ("conversion report: " + $r.FullName)
    $j = Get-Content $r.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    $Summary.conversion_report = $j
    if ($j.PSObject.Properties.Name -contains "status") { Say ("  status: " + $j.status) }
    foreach ($k in @("errors", "warnings")) { if ($j.PSObject.Properties.Name -contains $k) { foreach ($e in @($j.$k)) { Say ("  " + $k + ": " + ($e | ConvertTo-Json -Compress -Depth 4)) } } }
  }
  $mapJson = Get-ChildItem $Work -Recurse -Filter "map.json" -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($mapJson) {
    $m = Get-Content $mapJson.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    $dir = $mapJson.DirectoryName
    $missing = @()
    $txt = Get-Content $mapJson.FullName -Raw -Encoding UTF8
    foreach ($mm in [regex]::Matches($txt, '"([^"]+\.(glb|png|dds|jpg))"')) {
      $p = Join-Path $dir $mm.Groups[1].Value
      if (-not (Test-Path $p)) { $missing += $mm.Groups[1].Value }
    }
    Say ("map.json: " + $mapJson.FullName + "; missing referenced files: " + $missing.Count)
    $Summary.stage_map_json = [ordered]@{ file = $mapJson.FullName; missing = $missing;
      meshes = @(Get-ChildItem (Join-Path $dir "meshes") -ErrorAction SilentlyContinue).Count;
      collision = @(Get-ChildItem (Join-Path $dir "collision") -ErrorAction SilentlyContinue).Count;
      has_spawn = ($txt -match '"spawn"') }
    if ($missing.Count -gt 0) { Fail ("map.json ссылается на отсутствующие файлы: " + ($missing -join ", ")) }
  } else { Say "compile-map не оставил map.json в рабочей папке (см. log.txt); продолжаю сборкой мода" }
}

# ---------------------------------------------------------------- 2. mod project + build
$Project = Join-Path $Work "project"
Run "new-project" $Cli @("new-project", $Project, $Title, "--author", "Mytishchi skatepark map project", "--version", "1.0.0",
                         "--description", "ЦПКиО Мытищи: скейтпарк в реальном масштабе / Mytishchi CPKiO skatepark at real scale") | Out-Null
Run "import map" $Cli @("import", $Project, $GameDir, "map", $Scene, "--name", $MapName, "--id", $MapId) | Out-Null
Run "map show" $Cli @("map", "show", $Project) -AllowFail | Out-Null
Run "check" $Cli @("check", $Project) | Out-Null
$Out = Join-Path $Work "out"
$Zip = Join-Path $Work (($Title -replace '[^A-Za-z0-9.-]+', '_') + ".zip")
$buildArgs = @("build", $Project, $GameDir, $Out, "--package", $Zip, "--blender", $BlenderExe)
if ($Install) {
  if (Get-Process -Name "Skate" -ErrorAction SilentlyContinue) { Fail "skate. запущена: закройте игру перед установкой" }
  $buildArgs += "--install"
}
Run "build" $Cli $buildArgs | Out-Null
$modDirs = Get-ChildItem $Out -Directory -ErrorAction SilentlyContinue
foreach ($md in $modDirs) {
  Run ("verify-mod " + $md.Name) $Cli @("verify-mod", $md.FullName, $GameDir) -AllowFail | Out-Null
  Run ("inspect-mod " + $md.Name) $Cli @("inspect-mod", $md.FullName, $GameDir) -AllowFail | Out-Null
}
$reports = Get-ChildItem $Work -Recurse -Filter "conversion-report.json" -ErrorAction SilentlyContinue
$Summary.conversion_reports = @($reports | ForEach-Object { $_.FullName })
if (Test-Path $Zip) {
  $Summary.package = [ordered]@{ file = $Zip; bytes = (Get-Item $Zip).Length; sha256 = (Get-FileHash $Zip -Algorithm SHA256).Hash }
  $check = Join-Path $Work "unzip-check"
  Expand-Archive -Path $Zip -DestinationPath $check -Force
  $Summary.package.files = @(Get-ChildItem $check -Recurse -File).Count
  Say ("package: " + $Zip + " (" + $Summary.package.bytes + " bytes, sha256 " + $Summary.package.sha256 + ", files " + $Summary.package.files + ")")
} else { Say "пакет ZIP не создан (см. log.txt)" }
if ($Install) {
  Run "last-install" $Cli @("last-install", $GameDir) -AllowFail | Out-Null
  Say ("Установлено. Откат: """ + $Cli + """ undo-install """ + $GameDir + """")
}
$Summary.result = "ok"
$Summary.finished = (Get-Date).ToString("s")
$Summary | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $Work "summary.json") -Encoding UTF8
Say ("Готово / done. Папка: " + $Work)
Say "В игре: меню ReSkate -> MAP -> CUSTOM MAPS -> $MapName"
