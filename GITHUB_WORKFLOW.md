# GitHub Version Control Workflow

This guide documents the recommended Git branching, commit, pull request, and merge workflow for the **Enterprise Employee Analytics & Data Warehouse System**.

## 1. Initial Repository Setup
```bash
git init
git branch -M main
git add .gitignore .env.example requirements.txt packages.txt README.md
git commit -m "chore: initialize repository structure and configuration"
git remote add origin https://github.com/<your-username>/employee-analytics-data-warehouse.git
git push -u origin main
```

## 2. Feature Branch Workflow
Create dedicated feature branches for each architectural module:

```bash
# 1. Database Design (OLTP, Staging, DW, Stored Procedures)
git checkout -b feature/database-design
git add database/
git commit -m "feat(db): add MySQL 8+ OLTP, staging, star schema DW, and stored procedures"
git push -u origin feature/database-design

# 2. Dataset Sourcing & Synthetic Data Generator
git checkout main
git checkout -b feature/data-synthesizer
git add scripts/download_dataset.py scripts/generate_data.py src/etl/data_synthesizer.py
git commit -m "feat(etl): implement vectorized 100k+ HR data synthesizer with SCD2 history"
git push -u origin feature/data-synthesizer

# 3. Python OOP Entities, Database Singleton & Managers
git checkout main
git checkout -b feature/python-oop
git add config/ src/database/ src/entities/ src/managers/ src/utils/
git commit -m "feat(oop): add Singleton DatabaseConnection, entities, and CRUD/SCD2 managers"
git push -u origin feature/python-oop

# 4. ETL Pipeline & Tests
git checkout main
git checkout -b feature/etl-pipeline
git add src/etl/ scripts/initialize_database.py scripts/load_staging.py scripts/run_etl.py tests/
git commit -m "feat(etl): add idempotent ETL pipeline and pytest suite"
git push -u origin feature/etl-pipeline

# 5. Streamlit Application & Analytics Dashboard
git checkout main
git checkout -b feature/streamlit-dashboard
git add app.py pages/ .streamlit/
git commit -m "feat(ui): build multipage Streamlit HR portal and Plotly Star Schema dashboard"
git push -u origin feature/streamlit-dashboard

# 6. Diagrams & Documentation
git checkout main
git checkout -b feature/documentation
git add diagrams/ docs/ README.md GITHUB_WORKFLOW.md
git commit -m "docs: add editable Draw.io diagrams, project report, and deployment guide"
git push -u origin feature/documentation
```

## 3. Opening Pull Requests & Merging into `main`
Using the GitHub CLI (`gh`) or GitHub Web UI:
```bash
gh pr create --base main --head feature/database-design --title "feat: MySQL 8+ OLTP & Star Schema DW" --body "Implements 3NF OLTP, Staging, Star Schema DW, and Stored Procedures."
gh pr merge feature/database-design --squash --delete-branch
```
Always verify before committing that `.env`, `.streamlit/secrets.toml`, and large `data/generated/*.csv` files are ignored via `git status`.
