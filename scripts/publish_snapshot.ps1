param(
    [string]$Tag = ("kb-snapshot-" + (Get-Date -Format "yyyyMMdd")),
    [string]$SnapshotPath = "data/snapshot/cards.jsonl"
)

if (-not (Test-Path $SnapshotPath)) {
    Write-Error "Snapshot not found at $SnapshotPath. Run ingestion first."
    exit 1
}

$gh = if (Get-Command gh -ErrorAction SilentlyContinue) { "gh" } else { "C:\Program Files\GitHub CLI\gh.exe" }
& $gh release view $Tag 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $gh release create $Tag $SnapshotPath --title "KB Snapshot $Tag" --notes "Automated IdeaCard snapshot export from M6i ingestion."
} else {
    & $gh release upload $Tag $SnapshotPath --clobber
}
