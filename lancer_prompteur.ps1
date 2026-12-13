# Lance le prompteur du studio : démarre le serveur local d'enregistrement (il lit le texte), ouvre la page dans Chrome.
# Usage : powershell -ExecutionPolicy Bypass -File pipeline\son\prompteur\lancer_prompteur.ps1 [-Lecture chemin\lecture.md] [-Racine dossier\des\prises]
# Sans arguments, le profil local seance.json a priorité sur le dernier texte.
param([string]$Lecture = "", [string]$Racine = "")
$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 8778
$libre = ($Lecture -ne "" -or $Racine -ne "")
$profil = Join-Path $ici "seance.json"
if (-not $libre -and (Test-Path -LiteralPath $profil)) {
  $studio = if ($env:PROMPTEUR_STUDIO) { $env:PROMPTEUR_STUDIO } else { Resolve-Path "$ici\..\..\.." }
  $Lecture = Join-Path $studio (Get-Content -Raw -Encoding UTF8 -LiteralPath $profil | ConvertFrom-Json).lecture
}
$occupe = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $occupe) {
  $arguments = @("-I", "`"$ici\serveur.py`"", "--port", "$port")
  if ($Lecture -ne "") {
    $chemin = Resolve-Path -LiteralPath $Lecture -ErrorAction SilentlyContinue
    if (-not $chemin) { Write-Output "Texte de lecture introuvable : $Lecture"; exit 1 }
    $arguments += @("--lecture", "`"$($chemin.Path)`"")
  }
  if ($Racine -ne "") { $arguments += @("--racine", "`"$Racine`"") }
  # Fenêtre réduite : la fermer arrête le serveur.
  Start-Process -FilePath "python" -ArgumentList $arguments -WindowStyle Minimized
  for ($i = 0; $i -lt 25 -and -not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 200 }
} elseif ($libre) {
  Write-Output "Un serveur tourne déjà sur le port $port : -Lecture et -Racine sont ignorés. Choisis le texte dans la page (liste « Texte »), ou ferme la fenêtre du serveur et relance."
} else {
  Write-Output "Un serveur écoute déjà sur le port $port : je le réutilise (après une mise à jour du prompteur, ferme sa fenêtre et relance)."
}
$chrome = @("C:\Program Files\Google\Chrome\Application\chrome.exe", "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$url = "http://127.0.0.1:$port/prompteur.html"
if ($libre) { $url += "?libre=1" }
if ($chrome) { Start-Process $chrome $url } else { Start-Process $url }
Write-Output "Prompteur : $url"
