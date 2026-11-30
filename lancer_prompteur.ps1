# Lance le prompteur du studio : prépare le texte, démarre le serveur local d'enregistrement, ouvre la page dans Chrome.
# Usage : powershell -ExecutionPolicy Bypass -File pipeline\son\prompteur\lancer_prompteur.ps1 [-Lecture chemin\lecture.md] [-Racine dossier\des\prises]
# Les prises vont par défaut dans videos\01-ai2040-plan-a\son\voix\moi\ (un sous-dossier par bloc).
param([string]$Lecture = "", [string]$Racine = "")
$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($Lecture -ne "") { python -I "$ici\prepare.py" $Lecture } else { python -I "$ici\prepare.py" }
$port = 8778
$occupe = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $occupe) {
  $arguments = @("-I", "`"$ici\serveur.py`"", "--port", "$port")
  if ($Racine -ne "") { $arguments += @("--racine", "`"$Racine`"") }
  # Fenêtre réduite : la fermer arrête le serveur.
  Start-Process -FilePath "python" -ArgumentList $arguments -WindowStyle Minimized
  for ($i = 0; $i -lt 25 -and -not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 200 }
} else {
  Write-Output "Un serveur écoute déjà sur le port $port : je le réutilise (s'il vient d'une autre racine, ferme sa fenêtre et relance)."
}
$chrome = @("C:\Program Files\Google\Chrome\Application\chrome.exe", "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$url = "http://127.0.0.1:$port/prompteur.html"
if ($chrome) { Start-Process $chrome $url } else { Start-Process $url }
Write-Output "Prompteur : $url"
