Write-Host "Installing Backend Dependencies..."
backend\venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Error "Backend install failed"; exit 1 }

Write-Host "Running Migrations..."
cd backend
..\backend\venv\Scripts\alembic upgrade head
if ($LASTEXITCODE -ne 0) { Write-Warning "Migrations failed or already up to date" }
cd ..

Write-Host "Starting Backend Service on port 8001..."
Start-Process -FilePath "backend\venv\Scripts\python.exe" -ArgumentList "-m uvicorn main:app --reload --port 8001" -WorkingDirectory "backend" -WindowStyle Normal

Write-Host "Starting Frontend Dashboard on port 3000..."
cd dashboard
npm install
Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory "." -WindowStyle Normal
