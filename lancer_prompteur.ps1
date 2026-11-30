# Lance le prompteur du studio : démarre le serveur local d'enregistrement (il lit le texte), ouvre la page dans Chrome.
# Usage : powershell -ExecutionPolicy Bypass -File pipeline\son\prompteur\lancer_prompteur.ps1 [-Lecture chemin\lecture.md] [-Racine dossier\des\prises]
# Sans -Lecture : le dernier texte choisi dans la page (liste « Texte »), sinon les actes 0 et 1.
# Chaque texte a son dossier de prises (textes.json) : actes 0 et 1 -> videos\01-ai2040-plan-a\son\voix\moi\,
# test de micro -> son\voix\test_micro\. -Racine impose un autre dossier.
param([string]$Lecture = "", [string]$Racine = "")
$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 8778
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
} elseif ($Lecture -ne "" -or $Racine -ne "") {
  Write-Output "Un serveur tourne déjà sur le port $port : -Lecture et -Racine sont ignorés. Choisis le texte dans la page (liste « Texte »), ou ferme la fenêtre du serveur et relance."
} else {
  Write-Output "Un serveur écoute déjà sur le port $port : je le réutilise (après une mise à jour du prompteur, ferme sa fenêtre et relance)."
}
$chrome = @("C:\Program Files\Google\Chrome\Application\chrome.exe", "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$url = "http://127.0.0.1:$port/prompteur.html"
if ($chrome) { Start-Process $chrome $url } else { Start-Process $url }
Write-Output "Prompteur : $url"
