# sms-service

# 📚 Academic Microservice

**Product Backend Engineering — TrueByte Innovation LLP**

---

## 📌 Overview

The **Academic Microservice** is a core backend service responsible for managing academic structure and relationships within the School ERP system.

It handles:

* Academic Years
* Departments
* Classes & Sections
* Subjects
* Class–Subject Mapping
* Teaching Assignments
* Student–Subject Enrollments
* Automated Enrollment Workflows
* Audit Logging

This service follows a **microservice architecture** and communicates with:

* 👨‍🏫 **Teacher Service**
* 👨‍🎓 **Student Service**

---

# 🏗 Architecture

This service is built using:

* **FastAPI**
* **SQLAlchemy ORM**
* **PostgreSQL**
* **Pydantic (DTO Validation)**
* **BackgroundTasks (Async Processing)**

It follows:

* Clean layered structure
* Strict database constraints
* Role-based access control
* Background processing for heavy operations
* Microservice validation via internal tokens

---

# 📂 Project Structure

```
academic_service/
│
├── core/
│   ├── database.py
│   ├── security.py
│   └── config.py
│
├── models/
│   └── sql_models.py
│
├── schemas/
│   └── dto.py
│
├── services/
│   ├── teacher_client.py
│   └── student_client.py
│
├── routes.py
└── main.py
```

---

# 🗄 Database Models

### ✅ AcademicYear

* year_label (unique)
* start_date
* end_date
* is_current

### ✅ Department

* name (unique)
* description
* status (ACTIVE / INACTIVE)

### ✅ Class

* class_number
* department_id (FK)
* academic_year_id (FK)
* status (ACTIVE / ARCHIVED)

### ✅ Section

* section_name (unique)

### ✅ ClassSection

* class_id (FK)
* section_id (FK)
* academic_year_id (FK)
* class_teacher_id (FK → teachers service)
* capacity
* status

Unique constraint:

```
(class_id, section_id, academic_year_id)
```

### ✅ Subject

* subject_name
* subject_code (unique)
* department_id (FK)
* is_elective
* status

### ✅ ClassSubject

Maps subjects to classes.

Unique constraint:

```
(class_id, subject_id)
```

### ✅ TeachingAssignment

Maps:

```
teacher → class_section → subject → academic_year
```

Unique constraint:

```
(teacher_id, class_section_id, subject_id, academic_year_id)
```

### ✅ StudentSubjectEnrollment

Maps:

```
student → subject → class_section → academic_year
```

Unique constraint:

```
(student_id, subject_id, academic_year_id)
```

Indexed for:

* student_id
* class_section_id

### ✅ AuditLog

Tracks all actions performed by users.

---

# 🔐 Role-Based Access Control

Roles Supported:

* `ADMIN`
* `TEACHER`

Authorization enforced using:

```
require_role(["ADMIN"])
require_role(["ADMIN", "TEACHER"])
```

---

# 🔄 Microservice Communication

## Teacher Service

Used to:

* Validate teacher existence
* Fetch teacher department

## Student Service

Used to:

* Validate student existence
* Fetch students by class-section
* Count students for capacity validation

All internal requests:

* Authenticated using internal service token
* Timeout protected
* Error handled (504 / 502 cases)

---

# ⚙ Core Features

---

## 1️⃣ Academic Year Management

* Create
* Update (only if current)
* Delete (only if no classes exist)
* List

---

## 2️⃣ Department Management

* Create
* Update
* Soft delete (INACTIVE)
* List (only ACTIVE shown)

---

## 3️⃣ Class & Section Management

* Create class
* Archive class
* Create section
* Delete section (if not in use)
* Create class-section mapping
* Assign class teacher

---

## 4️⃣ Subject Management

* Create subject
* Update subject
* Soft delete subject
* List active subjects

---

## 5️⃣ Class–Subject Mapping

When a subject is assigned to a class:

* ClassSubject mapping is created
* Background auto-enrollment is triggered
* All students in active class-sections get enrolled automatically

---

## 6️⃣ Teaching Assignment Validation

Before assigning teacher:

System verifies:

* Subject exists & ACTIVE
* Academic year matches class-section
* Teacher department matches subject department
* Teacher department matches class department

Prevents cross-department assignments.

---

## 7️⃣ Student Subject Enrollment

### Manual Enrollment:

* Validates student existence
* Validates subject ACTIVE
* Validates class-subject mapping
* Enforces section capacity
* Prevents duplicates

---

## 8️⃣ Automatic Enrollment

Triggered when:

* Subject assigned to class
* Or manual auto-enroll endpoint used

Uses:

```
bulk_save_objects()
```

Includes:

* Duplicate protection
* Capacity enforcement
* Academic year consistency

Runs in background (non-blocking API).

---

# 📊 Enrollment Query APIs

Supports:

### 🔍 Filtered Enrollment Listing

```
GET /student-subject-enrollments
```

Optional filters:

* student_id
* class_section_id
* academic_year_id
* subject_id

Pagination:

* limit (max 500)
* offset

Returns:

```
{
  count,
  limit,
  offset,
  data: [...]
}
```

---

### 📘 Enrollments by Class Section

```
GET /class-sections/{cs_id}/enrollments
```

---

### 📚 Subjects by Student

```
GET /students/{student_id}/subjects
```

Optional:

* academic_year_id

---

# 🚀 Performance Optimizations

* Indexed enrollment queries
* Bulk insert for mass enrollment
* Background task processing
* Query filtering instead of full-table scans
* Limit cap protection

Scales safely to 1000+ students per class-section.

---

# 🛡 Data Integrity Protections

* Unique constraints on all critical mappings
* Foreign key enforcement
* Status checks before operations
* Academic year matching validation
* Capacity enforcement
* Duplicate prevention
* Safe exception handling (no internal error leakage)

---

# 🔎 Error Handling Strategy

* 400 → Validation errors
* 404 → Not found
* 409 → Conflict (duplicate)
* 502/504 → External service failure
* 500 → Internal server error (sanitized)

---

# 🧠 Design Principles Followed

* Single responsibility
* Clear entity boundaries
* Strict referential integrity
* No schema modification during feature expansion
* Safe microservice communication
* Clean transactional boundaries
* Background processing for heavy tasks

---

# 📦 Setup Instructions

### 1️⃣ Install Dependencies

```
pip install -r requirements.txt
```

### 2️⃣ Configure Environment

Set:

```
DATABASE_URL=
STUDENT_SERVICE_URL=
TEACHER_SERVICE_URL=
INTERNAL_SERVICE_TOKEN=
```

---

### 3️⃣ Run Service

```
uvicorn main:app --reload
```

---

# 🧪 API Documentation

Swagger UI:

```
http://localhost:8000/docs
```

---

# 🏁 Current Stability Status

✔ Production-safe
✔ Fully relationally consistent
✔ Auto-enrollment enabled
✔ Queryable enrollment data
✔ Role-protected endpoints
✔ No schema breakage
✔ Microservice-safe

---

# 🆕 Platform Updates (2026)

The service now includes cross-service orchestration and school-governance workflows beyond the original structure/enrollment scope.

## New endpoint groups

### 1) Academic operations and visibility

* `GET /academic/academic-years/{year_id}/current-term`
* `GET /academic/academic-structure/checkpoint`
* `GET /academic/admin/dashboard`
* `GET /academic/admin/dashboard/finance`
* `GET /academic/admin/dashboard/attendance`
* `GET /academic/admin/dashboard/assessment`
* `GET /academic/admin/reports/custom`

The dashboard now aggregates:

* Local academic counts (departments, class-sections, subjects, enrollments)
* Cross-service counts from Student and Teacher services
* Progression snapshot (active, graduated, transferred)
* Governance snapshot (open quality issues, consent records)
* Finance metrics (fee due/paid/balance + status rollups)
* Attendance metrics (school and class-level attendance trends)
* Assessment metrics (exam/report-card publication and performance rollups)

Custom reporting now supports filtered, export-ready admin slices across:

* Academic entities
* Attendance coverage
* Assessment outputs
* Finance summary views

### 2) Progression engine

* `POST /academic/progression/transitions/bulk`

Supports action workflows:

* `PROMOTE`
* `RETAIN`
* `TRANSFER`
* `GRADUATE`
* `ALUMNI_TRANSITION`

Includes capacity checks, nested transaction safety, enrollment sync, and detailed audit logging.

### 3) Unified calendar orchestration

* `GET /academic/calendar/unified`

Returns a single feed of:

* Holidays
* Exams
* Timetable changes
* Optional announcement events (if announcements table exists)

### 4) Scoped assignment visibility

* `GET /academic/teaching-assignments/scoped`

Supports role-aware scoping:

* Teacher self/class-teacher scopes
* Coordinator department scope
* Admin full scope

### 5) Privacy and consent

* `POST /academic/privacy/consents`
* `GET /academic/privacy/consents/{student_id}`
* `GET /academic/privacy/students/{student_id}/masked`

Adds consent upsert and role-based student data masking for privacy-safe data sharing.

### 6) Data quality workflow

* `GET /academic/data-quality/duplicates/students`
* `POST /academic/data-quality/issues`
* `PATCH /academic/data-quality/issues/{issue_id}/resolve`

Adds duplicate detection and issue queue lifecycle management.

### 7) Governance workflow

* `GET /academic/governance/retention-policies`
* `POST /academic/governance/backup-drills`

Adds data-retention visibility and backup-restore drill records.

## Role model update

Academic endpoints now include additional scoped roles where required (`COORDINATOR`, `PARENT`, `STUDENT`, `NON_TEACHING_STAFF`) in addition to `ADMIN` and `TEACHER`.

## DB migration note

To use privacy/data-quality/governance/alumni endpoints, apply:

* `ops/core_feature_migrations.sql`

---

# 📈 Future Enhancements (Optional)

* Enrollment analytics endpoints
* Academic year locking mechanism
* Caching layer (Redis)
* Async HTTP client (httpx)
* Event-driven Kafka integration
* Soft delete for enrollments
* Teacher workload reporting

