# Editable Architecture & Database Diagrams

All diagrams in this directory are standard **Draw.io (`.drawio`) XML files** that can be opened, edited, and exported in [diagrams.net](https://app.diagrams.net/) or the **Draw.io Integration** VS Code extension.

| File | Description |
| --- | --- |
| `architecture.drawio` | End-to-end system architecture from IBM HR Dataset & Synthesizer through Staging, OLTP, ETL, Star Schema DW, OOP Managers, and Streamlit Dashboard |
| `oltp_erd.drawio` | Normalized 3NF OLTP Entity-Relationship Diagram matching `database/01_create_oltp_schema.sql` |
| `dimensional_model.drawio` | OLAP Star Schema Diagram matching `database/03_create_warehouse_schema.sql` (including SCD Type 2 `Dim_Employee`) |
| `etl_pipeline.drawio` | Extract-Transform-Load orchestration flow with SCD Type 2 hash diffing and surrogate key resolution |
