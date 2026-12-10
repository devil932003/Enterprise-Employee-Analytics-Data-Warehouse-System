-- ============================================================================
-- 07_indexes_and_constraints.sql
-- Performance Indexes for 100,000+ Employee Scale (OLTP & OLAP)
-- ============================================================================

USE enterprise_hr_oltp;

CREATE INDEX idx_oltp_emp_dept_status ON Employees (department_id, status_id);
CREATE INDEX idx_oltp_emp_hire_date ON Employees (hire_date);
CREATE INDEX idx_oltp_assign_emp_active ON EmployeeAssignments (employee_id, is_active);
CREATE INDEX idx_oltp_assign_proj_active ON EmployeeAssignments (project_id, is_active);
CREATE INDEX idx_oltp_rev_emp_date ON PerformanceReviews (employee_id, review_date);
CREATE INDEX idx_oltp_rev_period ON PerformanceReviews (review_period);

USE enterprise_hr_dw;

CREATE INDEX idx_dw_dim_emp_biz_curr ON Dim_Employee (employee_id, is_current);
CREATE INDEX idx_dw_dim_emp_eff_range ON Dim_Employee (employee_id, effective_start_date, effective_end_date);
CREATE INDEX idx_dw_dim_emp_dept_curr ON Dim_Employee (department, is_current, status);
CREATE INDEX idx_dw_dim_date_yr_mo ON Dim_Date (year, month);
CREATE INDEX idx_dw_fact_emp ON Fact_PerformanceReviews (employee_key);
CREATE INDEX idx_dw_fact_dept_date ON Fact_PerformanceReviews (department_key, review_date_key);
CREATE INDEX idx_dw_fact_proj ON Fact_PerformanceReviews (project_key);
