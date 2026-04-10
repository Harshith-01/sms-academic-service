

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from core.db_errors import db_integrity_http_exception
from sqlalchemy import and_, text
from core.database import SessionLocal
from core.database import get_db
from core.security import require_role

from models.sql_models import (
    AcademicYear,
    AcademicTerm,
    Department,
    Class,
    Section,
    ClassSection,
    Subject,
    ClassSubject,
    TeachingAssignment,
    ElectiveGroup,
    ElectiveGroupSubject,
    StudentSubjectEnrollment,
    StudentAcademicInfo,
    AuditLog,
    Holiday,
)

from schemas.dto import *

from services.teacher_client import get_teacher_details
from services.student_client import (
    get_students_by_section,
    validate_student_exists,
    get_section_student_count
)
from services.assessment_client import is_assessment_service_ready
import logging

router = APIRouter(prefix="/academic", tags=["Academic Service"])
logger = logging.getLogger(__name__)


# =====================================================
# HELPER — AUDIT LOGGER
# =====================================================

def log_action(db: Session, action: str, entity: str, entity_id: str, user_id: str):
    db.add(
        AuditLog(
            action=action,
            entity=entity,
            entity_id=str(entity_id),
            performed_by=user_id
        )
    )


def log_action_detailed(
    db: Session,
    action: str,
    entity: str,
    entity_id: str,
    user_id: str,
    reason_code: str | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
):
    """
    Writes enhanced audit details when columns exist, otherwise falls back to base audit shape.
    """
    columns = {c.name for c in AuditLog.__table__.columns}
    payload = {
        "action": action,
        "entity": entity,
        "entity_id": str(entity_id),
        "performed_by": user_id,
    }
    if "reason_code" in columns:
        payload["reason_code"] = reason_code
    if "old_values" in columns:
        payload["old_values"] = old_values
    if "new_values" in columns:
        payload["new_values"] = new_values

    db.add(AuditLog(**payload))


def _resolve_teacher_id_for_user(db: Session, user_id: str) -> str | None:
    row = db.execute(
        text("SELECT id FROM teachers WHERE user_id = :user_id LIMIT 1"),
        {"user_id": user_id},
    ).first()
    return row[0] if row else None

#=====================================================
# HELPER - BULK ENROLLMENT
#=====================================================
def bulk_auto_enroll_students(
    class_section_id: int,
    subject_id: int
):
    db = SessionLocal()

    try:
        cs = db.get(ClassSection, class_section_id)
        if not cs:
            return

        student_list = get_students_by_section(
            cs.class_id,
            cs.section_id
        )

        if cs.status != "ACTIVE":
            return
        
        if not student_list:
            return

        if cs.capacity is not None and len(student_list) > cs.capacity:
            student_list = student_list[:cs.capacity]
        
        existing = db.query(StudentSubjectEnrollment.student_id).filter(
            StudentSubjectEnrollment.subject_id == subject_id,
            StudentSubjectEnrollment.academic_year_id == cs.academic_year_id,
            StudentSubjectEnrollment.class_section_id == cs.id
        ).all()

        existing_ids = {e[0] for e in existing}

        bulk_objects = []

        for s in student_list:
            student_id = s["student_id"]

            if student_id not in existing_ids:
                bulk_objects.append(
                    StudentSubjectEnrollment(
                        student_id=student_id,
                        subject_id=subject_id,
                        academic_year_id=cs.academic_year_id,
                        class_section_id=cs.id
                    )
                )

        if bulk_objects:
            db.bulk_save_objects(bulk_objects)
            db.commit()

    except Exception:
        db.rollback()
        logger.exception("bulk_auto_enroll_students_failed class_section_id=%s subject_id=%s", class_section_id, subject_id)
    finally:
        db.close()

# =====================================================
# ACADEMIC YEAR
# =====================================================

@router.post("/academic-years", response_model=AcademicYearOut)
def create_academic_year(
    data: AcademicYearCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    if data.end_date <= data.start_date:
        raise HTTPException(400, "End date must be after start date")

    try:
        if data.is_current:
            db.query(AcademicYear).filter(
                AcademicYear.is_current == True
            ).update({"is_current": False})

        year = AcademicYear(**data.model_dump())
        db.add(year)

        log_action(db, "CREATE", "AcademicYear", "NEW", user["user_id"])

        db.commit()
        db.refresh(year)

        return year

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Academic year already exists")


@router.patch("/academic-years/{year_id}")
def update_academic_year(
    year_id: int,
    data: AcademicYearUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    year = db.get(AcademicYear, year_id)
    if not year:
        raise HTTPException(404, "Academic year not found")

    if year.is_current is False:
        raise HTTPException(400, "Only current academic year can be updated")
    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(year, k, v)

        log_action(db, "UPDATE", "AcademicYear", year_id, user["user_id"])
        db.commit()

        return {"message": "Academic year updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate academic year")


@router.delete("/academic-years/{year_id}")
def delete_academic_year(
    year_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    year = db.get(AcademicYear, year_id)
    if not year:
        raise HTTPException(404, "Academic year not found")

    if db.query(Class).filter(Class.academic_year_id == year_id).first():
        raise HTTPException(400, "Cannot delete year with classes")

    db.delete(year)
    log_action(db, "DELETE", "AcademicYear", year_id, user["user_id"])
    db.commit()

    return {"message": "Academic year deleted"}


# =====================================================
# ACADEMIC TERM
# =====================================================

@router.post("/academic-terms", response_model=AcademicTermOut)
def create_academic_term(
    data: AcademicTermCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    if data.end_date <= data.start_date:
        raise HTTPException(400, "End date must be after start date")

    if not db.get(AcademicYear, data.academic_year_id):
        raise HTTPException(404, "Academic year not found")

    try:
        if data.is_current:
            db.query(AcademicTerm).filter(
                AcademicTerm.academic_year_id == data.academic_year_id,
                AcademicTerm.is_current == True
            ).update({"is_current": False})

        term = AcademicTerm(**data.model_dump())
        db.add(term)

        log_action(db, "CREATE", "AcademicTerm", "NEW", user["user_id"])
        db.commit()
        db.refresh(term)
        return term

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Academic term already exists")


@router.patch("/academic-terms/{term_id}")
def update_academic_term(
    term_id: int,
    data: AcademicTermUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    term = db.get(AcademicTerm, term_id)
    if not term:
        raise HTTPException(404, "Academic term not found")

    updates = data.model_dump(exclude_unset=True)

    start_date = updates.get("start_date", term.start_date)
    end_date = updates.get("end_date", term.end_date)
    if end_date <= start_date:
        raise HTTPException(400, "End date must be after start date")

    try:
        if updates.get("is_current") is True:
            db.query(AcademicTerm).filter(
                AcademicTerm.academic_year_id == term.academic_year_id,
                AcademicTerm.id != term.id,
                AcademicTerm.is_current == True
            ).update({"is_current": False})

        for k, v in updates.items():
            setattr(term, k, v)

        log_action(db, "UPDATE", "AcademicTerm", term_id, user["user_id"])
        db.commit()
        return {"message": "Academic term updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate term number for this academic year")


@router.delete("/academic-terms/{term_id}")
def delete_academic_term(
    term_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    term = db.get(AcademicTerm, term_id)
    if not term:
        raise HTTPException(404, "Academic term not found")

    db.delete(term)
    log_action(db, "DELETE", "AcademicTerm", term_id, user["user_id"])
    db.commit()
    return {"message": "Academic term deleted"}


@router.get("/academic-terms", response_model=list[AcademicTermOut])
def list_academic_terms(
    academic_year_id: int | None = None,
    is_current: bool | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    query = db.query(AcademicTerm)

    if academic_year_id is not None:
        query = query.filter(AcademicTerm.academic_year_id == academic_year_id)

    if is_current is not None:
        query = query.filter(AcademicTerm.is_current == is_current)

    return query.order_by(AcademicTerm.academic_year_id, AcademicTerm.term_number).all()


@router.get("/academic-years/{year_id}/terms", response_model=list[AcademicTermOut])
def list_terms_by_academic_year(
    year_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    if not db.get(AcademicYear, year_id):
        raise HTTPException(404, "Academic year not found")

    return db.query(AcademicTerm).filter(
        AcademicTerm.academic_year_id == year_id
    ).order_by(AcademicTerm.term_number).all()


@router.get("/academic-years/{year_id}/current-term", response_model=CurrentTermLookupOut)
def get_current_term_by_academic_year(
    year_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    if not db.get(AcademicYear, year_id):
        raise HTTPException(404, "Academic year not found")

    term = db.query(AcademicTerm).filter(
        AcademicTerm.academic_year_id == year_id,
        AcademicTerm.is_current == True
    ).first()

    return {
        "academic_year_id": year_id,
        "has_current_term": term is not None,
        "current_term": term,
    }


@router.get("/academic-structure/checkpoint", response_model=AcademicStructureCheckpointOut)
def academic_structure_checkpoint(
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    """
    Readiness endpoint for future modules (transfers, promotions, exams, marks, attendance).
    Keeps existing academic-year flows unchanged while exposing term-layer readiness.
    """
    year = None
    if academic_year_id is not None:
        year = db.get(AcademicYear, academic_year_id)
        if not year:
            raise HTTPException(404, "Academic year not found")
    else:
        year = db.query(AcademicYear).filter(AcademicYear.is_current == True).first()

    if not year:
        assessment_ready = is_assessment_service_ready()
        return {
            "academic_year_id": 0,
            "has_current_year": False,
            "has_any_terms": False,
            "has_current_term": False,
            "term_count": 0,
            "current_term": None,
            "module_flags": {
                "transfers_ready": False,
                "promotions_ready": False,
                "exams_ready": assessment_ready,
                "marks_ready": assessment_ready,
                "assignments_ready": assessment_ready,
                "attendance_ready": False,
                "assessment_service_ready": assessment_ready,
            },
        }

    terms_query = db.query(AcademicTerm).filter(AcademicTerm.academic_year_id == year.id)
    term_count = terms_query.count()
    current_term = terms_query.filter(AcademicTerm.is_current == True).first()

    terms_ready = term_count > 0 and current_term is not None
    assessment_ready = is_assessment_service_ready()

    return {
        "academic_year_id": year.id,
        "has_current_year": True,
        "has_any_terms": term_count > 0,
        "has_current_term": current_term is not None,
        "term_count": term_count,
        "current_term": current_term,
        "module_flags": {
            "transfers_ready": terms_ready,
            "promotions_ready": terms_ready,
            "exams_ready": terms_ready and assessment_ready,
            "marks_ready": terms_ready and assessment_ready,
            "assignments_ready": terms_ready and assessment_ready,
            "attendance_ready": terms_ready,
            "assessment_service_ready": assessment_ready,
        },
    }


# =====================================================
# DEPARTMENT
# =====================================================

@router.post("/departments", response_model=DepartmentOut)
def create_department(
    data: DepartmentCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    try:
        dept = Department(**data.model_dump())
        db.add(dept)

        log_action(db, "CREATE", "Department", "NEW", user["user_id"])
        db.commit()
        db.refresh(dept)

        return dept

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Department already exists")


@router.patch("/departments/{dept_id}")
def update_department(
    dept_id: int,
    data: DepartmentUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(404, "Department not found")

    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(dept, k, v)

        log_action(db, "UPDATE", "Department", dept_id, user["user_id"])
        db.commit()

        return {"message": "Department updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate department")


@router.delete("/departments/{dept_id}")
def soft_delete_department(
    dept_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(404, "Department not found")

    dept.status = "INACTIVE"

    log_action(db, "SOFT_DELETE", "Department", dept_id, user["user_id"])
    db.commit()

    return {"message": "Department deactivated"}


# =====================================================
# CLASS
# =====================================================

@router.post("/classes", response_model=ClassOut)
def create_class(
    data: ClassCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    if not db.get(AcademicYear, data.academic_year_id):
        raise HTTPException(404, "Academic year not found")

    if not db.get(Department, data.department_id):
        raise HTTPException(404, "Department not found")

    try:
        cls = Class(**data.model_dump())
        db.add(cls)

        log_action(db, "CREATE", "Class", "NEW", user["user_id"])
        db.commit()
        db.refresh(cls)

        return cls

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Class already exists")


@router.patch("/classes/{class_id}")
def update_class(
    class_id: int,
    data: ClassUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    cls = db.get(Class, class_id)
    if not cls:
        raise HTTPException(404, "Class not found")

    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(cls, k, v)

        log_action(db, "UPDATE", "Class", class_id, user["user_id"])
        db.commit()

        return {"message": "Class updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate class")


@router.delete("/classes/{class_id}")
def soft_delete_class(
    class_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    cls = db.get(Class, class_id)
    if not cls:
        raise HTTPException(404, "Class not found")

    cls.status = "ARCHIVED"

    log_action(db, "SOFT_DELETE", "Class", class_id, user["user_id"])
    db.commit()

    return {"message": "Class archived"}
# =====================================================
# SECTION
# =====================================================

@router.post("/sections", response_model=SectionOut)
def create_section(
    data: SectionCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    try:
        section = Section(**data.model_dump())
        db.add(section)

        log_action(db, "CREATE", "Section", "NEW", user["user_id"])
        db.commit()
        db.refresh(section)

        return section

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Section already exists")


@router.patch("/sections/{section_id}")
def update_section(
    section_id: int,
    data: SectionUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    section = db.get(Section, section_id)
    if not section:
        raise HTTPException(404, "Section not found")

    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(section, k, v)

        log_action(db, "UPDATE", "Section", section_id, user["user_id"])
        db.commit()

        return {"message": "Section updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate section name")


@router.delete("/sections/{section_id}")
def delete_section(
    section_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    section = db.get(Section, section_id)
    if not section:
        raise HTTPException(404, "Section not found")

    if db.query(ClassSection).filter(
        ClassSection.section_id == section_id
    ).first():
        raise HTTPException(400, "Cannot delete section in use")

    db.delete(section)

    log_action(db, "DELETE", "Section", section_id, user["user_id"])
    db.commit()

    return {"message": "Section deleted"}


# =====================================================
# CLASS SECTION
# =====================================================

@router.post("/class-sections", response_model=ClassSectionOut)
def create_class_section(
    data: ClassSectionCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    if not db.get(Class, data.class_id):
        raise HTTPException(404, "Class not found")

    if not db.get(Section, data.section_id):
        raise HTTPException(404, "Section not found")

    if not db.get(AcademicYear, data.academic_year_id):
        raise HTTPException(404, "Academic year not found")

    try:
        cs = ClassSection(**data.model_dump())
        db.add(cs)

        log_action(db, "CREATE", "ClassSection", "NEW", user["user_id"])
        db.commit()
        db.refresh(cs)

        return cs

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Class-section already exists for this year")


@router.patch("/class-sections/{cs_id}")
def update_class_section(
    cs_id: int,
    data: ClassSectionUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    cs = db.get(ClassSection, cs_id)
    if not cs:
        raise HTTPException(404, "Class section not found")

    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(cs, k, v)

        log_action(db, "UPDATE", "ClassSection", cs_id, user["user_id"])
        db.commit()

        return {"message": "Class section updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Update failed")


# =====================================================
# SUBJECT
# =====================================================

@router.post("/subjects", response_model=SubjectOut)
def create_subject(
    data: SubjectCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    if data.department_id and not db.get(Department, data.department_id):
        raise HTTPException(404, "Department not found")

    try:
        subject = Subject(**data.model_dump())
        db.add(subject)

        log_action(db, "CREATE", "Subject", "NEW", user["user_id"])
        db.commit()
        db.refresh(subject)

        return subject

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Subject code already exists")


@router.patch("/subjects/{subject_id}")
def update_subject(
    subject_id: int,
    data: SubjectUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    subject = db.get(Subject, subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")

    try:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(subject, k, v)

        log_action(db, "UPDATE", "Subject", subject_id, user["user_id"])
        db.commit()

        return {"message": "Subject updated"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate subject code")


@router.delete("/subjects/{subject_id}")
def soft_delete_subject(
    subject_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    subject = db.get(Subject, subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")

    subject.status = "INACTIVE"

    log_action(db, "SOFT_DELETE", "Subject", subject_id, user["user_id"])
    db.commit()

    return {"message": "Subject deactivated"}


# =====================================================
# TEACHING ASSIGNMENT
# =====================================================

@router.post("/teaching-assignments", response_model=TeachingAssignmentOut)
def create_teaching_assignment(
    data: TeachingAssignmentCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    class_section = db.get(ClassSection, data.class_section_id)
    if not class_section:
        raise HTTPException(404, "Class section not found")

    if data.academic_year_id != class_section.academic_year_id:
        raise HTTPException(400, "Academic year mismatch")

    subject = db.get(Subject, data.subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")

    if subject.status != "ACTIVE":
        raise HTTPException(400, "Subject is not active")
    
    teacher_data = get_teacher_details(data.teacher_id)
    details = teacher_data.get("details", {})
    teacher_department_id = details.get("department_id")

   
    if subject.department_id and teacher_department_id:
        if subject.department_id != teacher_department_id:
            raise HTTPException(
                400,
                "Teacher department mismatch with subject"
            )

    
    class_obj = db.get(Class, class_section.class_id)

    if class_obj.department_id and teacher_department_id:
        if class_obj.department_id != teacher_department_id:
            raise HTTPException(
                400,
                "Teacher department mismatch with class"
            )

    try:
        assignment = TeachingAssignment(**data.model_dump())
        db.add(assignment)

        log_action(db, "CREATE", "TeachingAssignment", "NEW", user["user_id"])
        db.commit()
        db.refresh(assignment)

        return assignment

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Duplicate teaching assignment")

@router.delete("/teaching-assignments/{assignment_id}")
def delete_teaching_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    assignment = db.get(TeachingAssignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "Assignment not found")

    db.delete(assignment)

    log_action(db, "DELETE", "TeachingAssignment", assignment_id, user["user_id"])
    db.commit()

    return {"message": "Assignment deleted"}


# =====================================================
# STUDENT ENROLLMENT (Capacity Enforced)
# =====================================================

@router.post("/student-subject-enrollments")
def enroll_student_subject(
    data: StudentSubjectEnrollCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    validate_student_exists(data.student_id)

    subject = db.get(Subject, data.subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")

    if subject.status != "ACTIVE":
        raise HTTPException(400, "Subject is not active")
    
    class_section = db.get(ClassSection, data.class_section_id)

    if not class_section:
        raise HTTPException(404, "Class section not found")
    
    if data.academic_year_id != class_section.academic_year_id:
        raise HTTPException(400, "Academic year mismatch")
    
    mapping = db.query(ClassSubject).filter(
        ClassSubject.class_id == class_section.class_id,
        ClassSubject.subject_id == data.subject_id
    ).first()
    if not mapping:
        raise HTTPException(400, "Subject not assigned to class")

    current_count = get_section_student_count(
        class_section.class_id,
        class_section.section_id
    )

    if current_count >= class_section.capacity:
        raise HTTPException(400, "Section capacity exceeded")

    try:
        enrollment = StudentSubjectEnrollment(**data.model_dump())
        db.add(enrollment)

        log_action(db, "CREATE", "StudentEnrollment", "NEW", user["user_id"])
        db.commit()

        return {"message": "Enrollment successful"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Already enrolled for this year")
    

# =====================================================
# LIST ENDPOINTS
# =====================================================

@router.get("/academic-years", response_model=list[AcademicYearOut])
def list_academic_years(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(AcademicYear).all()


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(Department).filter(Department.status != "INACTIVE").all()


@router.get("/classes", response_model=list[ClassOut])
def list_classes(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(Class).filter(Class.status != "ARCHIVED").all()


@router.get("/sections", response_model=list[SectionOut])
def list_sections(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(Section).all()


@router.get("/class-sections", response_model=list[ClassSectionOut])
def list_class_sections(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(ClassSection).filter(ClassSection.status == "ACTIVE").all()


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(Subject).filter(Subject.status == "ACTIVE").all()


@router.get("/teaching-assignments", response_model=list[TeachingAssignmentOut])
def list_teaching_assignments(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    return db.query(TeachingAssignment).all()

# =====================================================
# STUDENT SUBJECT ENROLLMENT — LIST (WITH FILTERS)
# =====================================================

@router.get("/student-subject-enrollments")
def list_student_subject_enrollments(
    student_id: str | None = None,
    class_section_id: int | None = None,
    academic_year_id: int | None = None,
    subject_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    """
    Retrieve student subject enrollments.
    Optional filters:
    - student_id
    - class_section_id
    - academic_year_id
    - subject_id
    Supports pagination.
    """

    query = db.query(StudentSubjectEnrollment)

    if student_id:
        query = query.filter(StudentSubjectEnrollment.student_id == student_id)

    if class_section_id:
        query = query.filter(
            StudentSubjectEnrollment.class_section_id == class_section_id
        )

    if academic_year_id:
        query = query.filter(
            StudentSubjectEnrollment.academic_year_id == academic_year_id
        )

    if subject_id:
        query = query.filter(
            StudentSubjectEnrollment.subject_id == subject_id
        )

    enrollments = query.offset(offset).limit(limit).all()

    results = []
    for e in enrollments:
        results.append({
            "id": e.id,
            "student_id": e.student_id,
            "subject_id": e.subject_id,
            "subject_name": e.subject.subject_name if e.subject else None,
            "academic_year_id": e.academic_year_id,
            "class_section_id": e.class_section_id,
            "created_at": e.created_at
        })

    return {
        "count": len(results),
        "limit": limit,
        "offset": offset,
        "data": results
    }

# =====================================================
# STUDENT SUBJECT ENROLLMENT — BY CLASS SECTION
# =====================================================

@router.get("/class-sections/{cs_id}/enrollments")
def list_enrollments_by_class_section(
    cs_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    """
    Retrieve all student enrollments for a given class section.
    """

    cs = db.get(ClassSection, cs_id)
    if not cs:
        raise HTTPException(404, "Class section not found")

    enrollments = db.query(StudentSubjectEnrollment).filter(
        StudentSubjectEnrollment.class_section_id == cs_id
    ).all()

    results = []
    for e in enrollments:
        results.append({
            "id": e.id,
            "student_id": e.student_id,
            "subject_id": e.subject_id,
            "subject_name": e.subject.subject_name if e.subject else None,
            "academic_year_id": e.academic_year_id,
            "created_at": e.created_at
        })

    return {
        "class_section_id": cs_id,
        "total_enrollments": len(results),
        "data": results
    }

# =====================================================
# STUDENT SUBJECT ENROLLMENT — SUBJECTS BY STUDENT
# =====================================================

@router.get("/students/{student_id}/subjects")
def list_subjects_by_student(
    student_id: str,
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    """
    Retrieve subjects enrolled by a specific student.
    Optional filter:
    - academic_year_id
    """

    query = db.query(StudentSubjectEnrollment).filter(
        StudentSubjectEnrollment.student_id == student_id
    )

    if academic_year_id:
        query = query.filter(
            StudentSubjectEnrollment.academic_year_id == academic_year_id
        )

    enrollments = query.all()

    results = []
    for e in enrollments:
        results.append({
            "subject_id": e.subject_id,
            "subject_name": e.subject.subject_name if e.subject else None,
            "academic_year_id": e.academic_year_id,
            "class_section_id": e.class_section_id
        })

    return {
        "student_id": student_id,
        "total_subjects": len(results),
        "data": results
    }

# =====================================================
# CLASS SUBJECT MAPPING
# =====================================================

@router.post("/classes/{class_id}/subjects")
def assign_subject_to_class(
    class_id: int,
    data: ClassSubjectCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    try:
        cls = db.get(Class, class_id)
        if not cls:
            raise HTTPException(404, "Class not found")

        subject = db.get(Subject, data.subject_id)
        if not subject:
            raise HTTPException(404, "Subject not found")

        if subject.status != "ACTIVE":
            raise HTTPException(400, "Subject is not active")
        
        mapping = ClassSubject(
            class_id=class_id,
            subject_id=data.subject_id,
            is_mandatory=data.is_mandatory
        )
        db.add(mapping)

        log_action(
            db,
            "CREATE",
            "ClassSubject",
            f"{class_id}-{data.subject_id}",
            user["user_id"]
        )

        db.commit()
        

        # Fetch class sections
        class_sections = db.query(ClassSection).filter(
            ClassSection.class_id == class_id,
            ClassSection.status == "ACTIVE"
        ).all()

        # Use background processing
        for cs in class_sections:
            background_tasks.add_task(
                bulk_auto_enroll_students,
                cs.id,
                data.subject_id
            )

        return {"message": "Subject assigned and enrollment scheduled"}

    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Subject already assigned to class")

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        logger.exception("Class subject assignment failed")
        raise HTTPException(500, "Internal server error")

@router.delete("/classes/{class_id}/subjects/{subject_id}")
def remove_subject_from_class(
    class_id: int,
    subject_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    mapping = db.query(ClassSubject).filter(
        and_(
            ClassSubject.class_id == class_id,
            ClassSubject.subject_id == subject_id
        )
    ).first()

    if not mapping:
        raise HTTPException(404, "Mapping not found")

    db.delete(mapping)

    log_action(db, "DELETE", "ClassSubject",
               f"{class_id}-{subject_id}", user["user_id"])
    db.commit()

    return {"message": "Subject removed from class"}


# =====================================================
# ASSIGN CLASS TEACHER
# =====================================================

@router.patch("/class-sections/{cs_id}/assign-teacher")
def assign_class_teacher(
    cs_id: int,
    data: AssignClassTeacher,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    cs = db.get(ClassSection, cs_id)
    if not cs:
        raise HTTPException(404, "Class section not found")

    if cs.status != "ACTIVE":
        raise HTTPException(400, "Class section is not active")
    
    teacher_data = get_teacher_details(data.teacher_id)
    details = teacher_data.get("details", {})
    teacher_department_id = details.get("department_id")

    class_obj = db.get(Class, cs.class_id)

    if class_obj.department_id and teacher_department_id:
        if class_obj.department_id != teacher_department_id:
            raise HTTPException(
                400,
                "Teacher department mismatch with class"
            )

    cs.class_teacher_id = data.teacher_id

    log_action(db, "ASSIGN_TEACHER", "ClassSection",
               cs_id, user["user_id"])
    db.commit()

    return {"message": "Class teacher assigned"}


# =====================================================
# STUDENT ENROLLMENT DELETE
# =====================================================

@router.delete("/student-subject-enrollments/{enrollment_id}")
def delete_student_enrollment(
    enrollment_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    enrollment = db.get(StudentSubjectEnrollment, enrollment_id)
    if not enrollment:
        raise HTTPException(404, "Enrollment not found")

    db.delete(enrollment)

    log_action(db, "DELETE", "StudentEnrollment",
               enrollment_id, user["user_id"])
    db.commit()

    return {"message": "Enrollment deleted"}



#=======================================================
#Auto entroll students
#=======================================================
@router.post("/auto-enroll/{student_id}")
def auto_enroll_student(
    student_id: str,
    class_section_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    try:
        validate_student_exists(student_id)

        cs = db.get(ClassSection, class_section_id)
        if not cs:
            raise HTTPException(404, "Class section not found")

        subjects = db.query(ClassSubject).filter(
            ClassSubject.class_id == cs.class_id
        ).all()

        # Fetch existing enrollments in ONE query
        existing = db.query(StudentSubjectEnrollment.subject_id).filter(
            StudentSubjectEnrollment.student_id == student_id,
            StudentSubjectEnrollment.academic_year_id == cs.academic_year_id,
            StudentSubjectEnrollment.class_section_id == cs.id
        ).all()

        existing_subject_ids = {e[0] for e in existing}

        bulk_objects = []

        for subj in subjects:
            if subj.subject_id not in existing_subject_ids:
                bulk_objects.append(
                    StudentSubjectEnrollment(
                        student_id=student_id,
                        subject_id=subj.subject_id,
                        academic_year_id=cs.academic_year_id,
                        class_section_id=cs.id
                    )
                )

        if bulk_objects:
            try:
                db.bulk_save_objects(bulk_objects)
            except Exception:
                db.rollback()
                logger.exception("Bulk enrollment failed")
                raise HTTPException(500, "Enrollment failed")

        log_action(
            db,
            "AUTO_ENROLL",
            "StudentEnrollment",
            student_id,
            user["user_id"]
        )

        db.commit()
        return {"message": "Student auto-enrolled in class subjects"}

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        logger.exception("Auto enrollment failed")
        raise HTTPException(500, "Internal server error")


# =====================================================
# STUDENT PROMOTION (bulk, year-end)
# =====================================================

@router.post("/promotions/bulk")
def bulk_promote_students(
    data: BulkPromotionCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    """
    Promote all active students from a source class-section to a target class-section.
    Creates a new StudentAcademicInfo record (is_current=True) for the new year.
    Marks old record as is_current=False.
    Auto-enrolls students in target section subjects.
    """
    from models.sql_models import StudentAcademicInfo

    source_cs = db.get(ClassSection, data.source_class_section_id)
    if not source_cs:
        raise HTTPException(404, "Source class section not found")

    target_cs = db.get(ClassSection, data.target_class_section_id)
    if not target_cs:
        raise HTTPException(404, "Target class section not found")

    if target_cs.status != "ACTIVE":
        raise HTTPException(400, "Target class section is not active")

    # Check target capacity
    target_current_count = (
        db.query(StudentAcademicInfo)
        .filter(
            StudentAcademicInfo.class_section_id == data.target_class_section_id,
            StudentAcademicInfo.is_current.is_(True),
        )
        .count()
    )

    # Get students in source section with current academic record
    source_academic_records = (
        db.query(StudentAcademicInfo)
        .filter(
            StudentAcademicInfo.class_section_id == data.source_class_section_id,
            StudentAcademicInfo.is_current.is_(True),
        )
        .all()
    )

    if not source_academic_records:
        raise HTTPException(404, "No active students found in source class section")

    if target_cs.capacity and (target_current_count + len(source_academic_records)) > target_cs.capacity:
        raise HTTPException(400, f"Target capacity ({target_cs.capacity}) would be exceeded")

    # Get target class subjects for enrollment
    target_subjects = db.query(ClassSubject).filter(
        ClassSubject.class_id == target_cs.class_id
    ).all()
    target_subject_ids = [s.subject_id for s in target_subjects]

    promoted = 0
    errors = []

    for record in source_academic_records:
        try:
            with db.begin_nested():
                # Mark old record as not current
                record.is_current = False

                # Create new academic record for target year/section
                new_record = StudentAcademicInfo(
                    student_id=record.student_id,
                    program_name=record.program_name,
                    department=record.department,
                    class_section_id=data.target_class_section_id,
                    semester_year=data.new_semester_year,
                    enrollment_date=data.promotion_date,
                    academic_status="Active",
                    is_current=True,
                )
                db.add(new_record)

                # Auto-enroll in new subjects (if not already enrolled)
                for subj_id in target_subject_ids:
                    existing_enroll = db.query(StudentSubjectEnrollment).filter(
                        StudentSubjectEnrollment.student_id == record.student_id,
                        StudentSubjectEnrollment.subject_id == subj_id,
                        StudentSubjectEnrollment.academic_year_id == target_cs.academic_year_id,
                        StudentSubjectEnrollment.class_section_id == data.target_class_section_id,
                    ).first()
                    if not existing_enroll:
                        db.add(StudentSubjectEnrollment(
                            student_id=record.student_id,
                            subject_id=subj_id,
                            academic_year_id=target_cs.academic_year_id,
                            class_section_id=data.target_class_section_id,
                        ))

                promoted += 1

        except Exception as e:
            errors.append(f"Student {record.student_id}: {str(e)}")

    log_action(db, "BULK_PROMOTE", "StudentPromotion", str(data.source_class_section_id), user["user_id"])
    db.commit()

    return {
        "promoted_count": promoted,
        "error_count": len(errors),
        "errors": errors,
        "source_class_section_id": data.source_class_section_id,
        "target_class_section_id": data.target_class_section_id,
    }


# =====================================================
# ADMIN DASHBOARD SUMMARY
# =====================================================

@router.get("/admin/dashboard")
def admin_dashboard(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    from models.sql_models import (
        AuditLog, StudentSubjectEnrollment as SSE, StudentAcademicInfo
    )
    from sqlalchemy import func as sqlfunc

    current_year = db.query(AcademicYear).filter(AcademicYear.is_current.is_(True)).first()
    current_term = None
    if current_year:
        current_term = db.query(AcademicTerm).filter(
            AcademicTerm.academic_year_id == current_year.id,
            AcademicTerm.is_current.is_(True)
        ).first()

    # Counts from local tables
    department_count = db.query(Department).filter(Department.status == "ACTIVE").count()
    active_class_sections = db.query(ClassSection).filter(ClassSection.status == "ACTIVE").count()
    subject_count = db.query(Subject).filter(Subject.status == "ACTIVE").count()
    enrollment_count = db.query(SSE).count()

    # Try to get counts from other services (graceful degradation)
    student_count = _try_get_count(f"{_student_service_url()}/students/count")
    teacher_count = _try_get_count(f"{_teacher_service_url()}/teachers/count")

    progression_snapshot = {
        "active_academic_records": db.query(StudentAcademicInfo).filter(StudentAcademicInfo.is_current.is_(True)).count(),
        "graduated_records": db.query(StudentAcademicInfo).filter(StudentAcademicInfo.academic_status == "Graduated").count(),
        "transferred_records": db.query(StudentAcademicInfo).filter(StudentAcademicInfo.academic_status == "Transferred").count(),
    }

    governance_snapshot = {
        "open_data_quality_issues": None,
        "consent_records": None,
    }
    try:
        governance_snapshot["open_data_quality_issues"] = db.execute(
            text("SELECT COUNT(*) FROM data_quality_issues WHERE status = 'OPEN'")
        ).scalar()
    except Exception:
        pass
    try:
        governance_snapshot["consent_records"] = db.execute(
            text("SELECT COUNT(*) FROM parent_consents")
        ).scalar()
    except Exception:
        pass

    return {
        "academic_year": {
            "id": current_year.id if current_year else None,
            "label": current_year.year_label if current_year else None,
            "is_current": bool(current_year),
        },
        "current_term": {
            "id": current_term.id if current_term else None,
            "name": current_term.term_name if current_term else None,
        },
        "counts": {
            "departments": department_count,
            "active_class_sections": active_class_sections,
            "active_subjects": subject_count,
            "total_enrollments": enrollment_count,
            "students": student_count,
            "teachers": teacher_count,
        },
        "progression": progression_snapshot,
        "governance": governance_snapshot,
    }


@router.get("/admin/dashboard/finance")
def admin_dashboard_finance(
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "SUPERADMIN"]))
):
    where_clause = ""
    params: dict = {}
    if academic_year_id is not None:
        where_clause = "WHERE academic_year_id = :academic_year_id"
        params["academic_year_id"] = academic_year_id

    totals = db.execute(
        text(
            f"""
            SELECT
                COALESCE(SUM(total_amount), 0) AS total_due,
                COALESCE(SUM(amount_paid), 0) AS total_paid,
                COALESCE(SUM(balance_amount), 0) AS total_balance,
                COUNT(*) AS term_count
            FROM student_fee_terms
            {where_clause}
            """
        ),
        params,
    ).mappings().first()

    status_rows = db.execute(
        text(
            f"""
            SELECT status, COUNT(*) AS count
            FROM student_fee_terms
            {where_clause}
            GROUP BY status
            ORDER BY status
            """
        ),
        params,
    ).mappings().all()

    payment_rows = db.execute(
        text(
            """
            SELECT COALESCE(SUM(fp.payment_amount), 0) AS total_payments, COUNT(fp.id) AS payment_count
            FROM fee_payments fp
            JOIN student_fee_terms sft ON sft.id = fp.term_id
            """
            + ("WHERE sft.academic_year_id = :academic_year_id" if academic_year_id is not None else "")
        ),
        params,
    ).mappings().first()

    return {
        "academic_year_id": academic_year_id,
        "totals": {
            "total_due": str(totals["total_due"]),
            "total_paid": str(totals["total_paid"]),
            "total_balance": str(totals["total_balance"]),
            "term_count": int(totals["term_count"]),
            "payment_count": int(payment_rows["payment_count"]),
            "payment_amount": str(payment_rows["total_payments"]),
        },
        "status_breakdown": [{"status": row["status"], "count": int(row["count"])} for row in status_rows],
    }


@router.get("/admin/dashboard/attendance")
def admin_dashboard_attendance(
    academic_term_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "SUPERADMIN"]))
):
    params: dict = {}
    where_clause = ""
    if academic_term_id is not None:
        where_clause = "WHERE s.academic_term_id = :academic_term_id"
        params["academic_term_id"] = academic_term_id

    attendance_totals = db.execute(
        text(
            f"""
            SELECT
                COUNT(DISTINCT s.id) AS session_count,
                COUNT(a.id) AS total_absence_records
            FROM attendance_sessions s
            LEFT JOIN attendance_absences a ON a.session_id = s.id
            {where_clause}
            """
        ),
        params,
    ).mappings().first()

    teacher_totals = db.execute(
        text(
            """
            SELECT
                COUNT(*) AS teacher_records,
                COALESCE(SUM(CASE WHEN status IN ('PRESENT','LATE') THEN 1 ELSE 0 END), 0) AS teacher_present,
                COALESCE(SUM(CASE WHEN status = 'ABSENT' THEN 1 ELSE 0 END), 0) AS teacher_absent
            FROM teacher_attendance
            """
        )
    ).mappings().first()

    student_attendance_percent = None
    if attendance_totals["session_count"]:
        # Approximation: each absence row is one missed slot.
        student_attendance_percent = round(
            max(
                0.0,
                100.0 - (float(attendance_totals["total_absence_records"]) / float(attendance_totals["session_count"]) * 100.0),
            ),
            2,
        )

    teacher_attendance_percent = None
    teacher_base = float(teacher_totals["teacher_records"] or 0)
    if teacher_base > 0:
        teacher_attendance_percent = round((float(teacher_totals["teacher_present"]) / teacher_base) * 100.0, 2)

    return {
        "academic_term_id": academic_term_id,
        "student": {
            "session_count": int(attendance_totals["session_count"] or 0),
            "absence_records": int(attendance_totals["total_absence_records"] or 0),
            "attendance_percent_estimate": student_attendance_percent,
        },
        "teacher": {
            "records": int(teacher_totals["teacher_records"] or 0),
            "present_records": int(teacher_totals["teacher_present"] or 0),
            "absent_records": int(teacher_totals["teacher_absent"] or 0),
            "attendance_percent": teacher_attendance_percent,
        },
    }


@router.get("/admin/dashboard/assessment")
def admin_dashboard_assessment(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "SUPERADMIN"]))
):
    payload = {
        "exam_count": None,
        "assignment_count": None,
        "report_card_count": None,
    }
    try:
        payload["exam_count"] = int(db.execute(text("SELECT COUNT(*) FROM exams")).scalar() or 0)
    except Exception:
        payload["exam_count"] = None
    try:
        payload["assignment_count"] = int(db.execute(text("SELECT COUNT(*) FROM assignments")).scalar() or 0)
    except Exception:
        payload["assignment_count"] = None
    try:
        payload["report_card_count"] = int(db.execute(text("SELECT COUNT(*) FROM report_cards")).scalar() or 0)
    except Exception:
        payload["report_card_count"] = None
    return payload


@router.get("/admin/reports/custom")
def custom_admin_report(
    metric: str = Query(..., description="One of: fees, attendance_student, attendance_teacher, admissions"),
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "SUPERADMIN"]))
):
    metric_value = metric.strip().lower()
    if metric_value not in {"fees", "attendance_student", "attendance_teacher", "admissions"}:
        raise HTTPException(400, "Unsupported metric")

    if start_date and end_date and end_date < start_date:
        raise HTTPException(400, "end_date cannot be before start_date")

    if metric_value == "fees":
        query = "SELECT status, COUNT(*) AS count, COALESCE(SUM(balance_amount), 0) AS total_balance FROM student_fee_terms GROUP BY status ORDER BY status"
        rows = db.execute(text(query)).mappings().all()
        return {"metric": metric_value, "rows": [{"status": r["status"], "count": int(r["count"]), "total_balance": str(r["total_balance"])} for r in rows]}

    if metric_value == "attendance_student":
        where = []
        params: dict = {}
        if start_date:
            where.append("s.attendance_date >= :start_date")
            params["start_date"] = start_date
        if end_date:
            where.append("s.attendance_date <= :end_date")
            params["end_date"] = end_date
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        rows = db.execute(
            text(
                f"""
                SELECT s.class_section_id, COUNT(DISTINCT s.id) AS sessions, COUNT(a.id) AS absences
                FROM attendance_sessions s
                LEFT JOIN attendance_absences a ON a.session_id = s.id
                {where_sql}
                GROUP BY s.class_section_id
                ORDER BY s.class_section_id
                """
            ),
            params,
        ).mappings().all()
        return {"metric": metric_value, "rows": [dict(row) for row in rows]}

    if metric_value == "attendance_teacher":
        where = []
        params: dict = {}
        if start_date:
            where.append("attendance_date >= :start_date")
            params["start_date"] = start_date
        if end_date:
            where.append("attendance_date <= :end_date")
            params["end_date"] = end_date
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        rows = db.execute(
            text(
                f"""
                SELECT teacher_id,
                       COUNT(*) AS total_days,
                       SUM(CASE WHEN status IN ('PRESENT','LATE') THEN 1 ELSE 0 END) AS present_days,
                       SUM(CASE WHEN status = 'ABSENT' THEN 1 ELSE 0 END) AS absent_days
                FROM teacher_attendance
                {where_sql}
                GROUP BY teacher_id
                ORDER BY teacher_id
                """
            ),
            params,
        ).mappings().all()
        return {"metric": metric_value, "rows": [dict(row) for row in rows]}

    rows = db.execute(
        text(
            """
            SELECT fees_payment_status, COUNT(*) AS count
            FROM student_admissions
            GROUP BY fees_payment_status
            ORDER BY fees_payment_status
            """
        )
    ).mappings().all()
    return {"metric": metric_value, "rows": [dict(row) for row in rows]}


def _student_service_url():
    import os
    return os.getenv("STUDENT_SERVICE_URL", "").rstrip("/")


def _teacher_service_url():
    import os
    return os.getenv("TEACHER_SERVICE_URL", "").rstrip("/")


def _try_get_count(url: str) -> int | None:
    import requests as req
    import os
    token = os.getenv("INTERNAL_SERVICE_TOKEN", "")
    name = os.getenv("INTERNAL_SERVICE_NAME", "academic-service")
    if not url.startswith("http"):
        return None
    try:
        r = req.get(url, headers={"Authorization": f"Bearer {token}", "X-Internal-Service": name}, timeout=2)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                if "count" in data and isinstance(data.get("count"), int):
                    return data.get("count")
                if "total_students" in data and isinstance(data.get("total_students"), int):
                    return data.get("total_students")
                if "total_teachers" in data and isinstance(data.get("total_teachers"), int):
                    return data.get("total_teachers")
                nested = data.get("data")
                if isinstance(nested, dict) and isinstance(nested.get("count"), int):
                    return nested.get("count")
    except Exception:
        pass
    return None


# =====================================================
# SCHOOL SETTINGS
# =====================================================

@router.get("/school-settings")
def get_school_settings(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER"]))
):
    from models.sql_models import SchoolSettings
    settings = db.get(SchoolSettings, 1)
    if not settings:
        raise HTTPException(404, "School settings not configured")
    return settings


@router.put("/school-settings")
def update_school_settings(
    data: SchoolSettingsUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    from models.sql_models import SchoolSettings
    settings = db.get(SchoolSettings, 1)
    if not settings:
        raise HTTPException(404, "School settings not configured")

    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(settings, k, v)
    settings.updated_by = user["user_id"]

    log_action(db, "UPDATE", "SchoolSettings", "1", user["user_id"])
    db.commit()
    db.refresh(settings)
    return settings


# =====================================================
# HOLIDAYS
# =====================================================

@router.post("/holidays", status_code=201)
def create_holiday(
    data: HolidayCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    from models.sql_models import Holiday
    try:
        holiday = Holiday(
            academic_year_id=data.academic_year_id,
            holiday_date=data.holiday_date,
            name=data.name,
            holiday_type=data.holiday_type,
            created_by=user["user_id"],
        )
        db.add(holiday)
        log_action(db, "CREATE", "Holiday", str(data.holiday_date), user["user_id"])
        db.commit()
        db.refresh(holiday)
        return holiday
    except IntegrityError as exc:
        db.rollback()
        raise db_integrity_http_exception(exc, fallback_status=409, fallback_detail="Holiday already exists for this date in this academic year")


@router.get("/holidays")
def list_holidays(
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER", "STUDENT", "NON_TEACHING_STAFF", "PARENT"]))
):
    from models.sql_models import Holiday
    query = db.query(Holiday)
    if academic_year_id:
        query = query.filter(Holiday.academic_year_id == academic_year_id)
    return query.order_by(Holiday.holiday_date).all()


@router.delete("/holidays/{holiday_id}")
def delete_holiday(
    holiday_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"]))
):
    from models.sql_models import Holiday
    holiday = db.get(Holiday, holiday_id)
    if not holiday:
        raise HTTPException(404, "Holiday not found")
    db.delete(holiday)
    log_action(db, "DELETE", "Holiday", holiday_id, user["user_id"])
    db.commit()
    return {"message": "Holiday deleted"}


# =====================================================
# PROGRESSION ENGINE (PROMOTE/RETAIN/TRANSFER/GRADUATE/ALUMNI)
# =====================================================

@router.post("/progression/transitions/bulk")
def bulk_progression_transition(
    data: AcademicProgressionBulkCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    if not data.source_class_section_id and not data.student_ids:
        raise HTTPException(400, "Provide source_class_section_id or student_ids")

    target_cs = None
    if data.action in {ProgressionAction.PROMOTE, ProgressionAction.TRANSFER}:
        if not data.target_class_section_id:
            raise HTTPException(400, "target_class_section_id is required for promote/transfer")
        target_cs = db.get(ClassSection, data.target_class_section_id)
        if not target_cs:
            raise HTTPException(404, "Target class section not found")
        if target_cs.status != "ACTIVE":
            raise HTTPException(400, "Target class section must be ACTIVE")

    current_records_q = db.query(StudentAcademicInfo).filter(StudentAcademicInfo.is_current.is_(True))
    if data.source_class_section_id:
        current_records_q = current_records_q.filter(StudentAcademicInfo.class_section_id == data.source_class_section_id)
    if data.student_ids:
        current_records_q = current_records_q.filter(StudentAcademicInfo.student_id.in_(sorted(set(data.student_ids))))

    current_records = current_records_q.all()
    if not current_records:
        raise HTTPException(404, "No matching active academic records found")

    if target_cs and target_cs.capacity:
        target_count = (
            db.query(StudentAcademicInfo)
            .filter(
                StudentAcademicInfo.class_section_id == target_cs.id,
                StudentAcademicInfo.is_current.is_(True),
            )
            .count()
        )
        if target_count + len(current_records) > target_cs.capacity:
            raise HTTPException(400, f"Target capacity ({target_cs.capacity}) will be exceeded")

    effective_date = data.effective_date or date.today()
    success = 0
    errors: list[str] = []

    for record in current_records:
        old_snapshot = {
            "student_id": record.student_id,
            "class_section_id": record.class_section_id,
            "semester_year": record.semester_year,
            "academic_status": record.academic_status,
            "is_current": record.is_current,
        }
        try:
            with db.begin_nested():
                if data.action in {ProgressionAction.PROMOTE, ProgressionAction.TRANSFER, ProgressionAction.RETAIN}:
                    destination_cs = target_cs if target_cs else db.get(ClassSection, record.class_section_id)
                    if not destination_cs:
                        raise HTTPException(404, "Destination class section not found")

                    record.is_current = False
                    if data.action == ProgressionAction.TRANSFER:
                        record.academic_status = "Transferred"
                    elif data.action == ProgressionAction.RETAIN:
                        record.academic_status = "Retained"

                    new_record = StudentAcademicInfo(
                        student_id=record.student_id,
                        program_name=record.program_name,
                        department=record.department,
                        class_section_id=destination_cs.id,
                        semester_year=data.new_semester_year or record.semester_year,
                        enrollment_date=effective_date,
                        academic_status="Active",
                        is_current=True,
                    )
                    db.add(new_record)

                    target_subjects = db.query(ClassSubject).filter(ClassSubject.class_id == destination_cs.class_id).all()
                    for subj in target_subjects:
                        exists = db.query(StudentSubjectEnrollment.id).filter(
                            StudentSubjectEnrollment.student_id == record.student_id,
                            StudentSubjectEnrollment.subject_id == subj.subject_id,
                            StudentSubjectEnrollment.academic_year_id == destination_cs.academic_year_id,
                            StudentSubjectEnrollment.class_section_id == destination_cs.id,
                        ).first()
                        if not exists:
                            db.add(
                                StudentSubjectEnrollment(
                                    student_id=record.student_id,
                                    subject_id=subj.subject_id,
                                    academic_year_id=destination_cs.academic_year_id,
                                    class_section_id=destination_cs.id,
                                )
                            )

                elif data.action == ProgressionAction.GRADUATE:
                    record.is_current = False
                    record.academic_status = "Graduated"

                elif data.action == ProgressionAction.ALUMNI_TRANSITION:
                    record.is_current = False
                    record.academic_status = "Alumni"
                    db.execute(
                        text(
                            """
                            INSERT INTO alumni_profiles (student_id, transitioned_on, notes, transitioned_by)
                            VALUES (:student_id, :transitioned_on, :notes, :transitioned_by)
                            ON CONFLICT (student_id) DO UPDATE
                            SET transitioned_on = EXCLUDED.transitioned_on,
                                notes = EXCLUDED.notes,
                                transitioned_by = EXCLUDED.transitioned_by,
                                updated_at = NOW()
                            """
                        ),
                        {
                            "student_id": record.student_id,
                            "transitioned_on": effective_date,
                            "notes": data.notes,
                            "transitioned_by": user["user_id"],
                        },
                    )

                log_action_detailed(
                    db,
                    action=f"PROGRESSION_{data.action.value}",
                    entity="StudentAcademicInfo",
                    entity_id=record.student_id,
                    user_id=user["user_id"],
                    reason_code=data.reason_code,
                    old_values=old_snapshot,
                    new_values={
                        "action": data.action.value,
                        "target_class_section_id": data.target_class_section_id,
                        "effective_date": str(effective_date),
                        "new_semester_year": data.new_semester_year,
                    },
                )

                success += 1

        except HTTPException as exc:
            errors.append(f"{record.student_id}: {exc.detail}")
        except Exception as exc:
            errors.append(f"{record.student_id}: {str(exc)}")

    db.commit()
    return {
        "action": data.action.value,
        "processed": len(current_records),
        "success_count": success,
        "error_count": len(errors),
        "errors": errors[:200],
    }


# =====================================================
# UNIFIED CALENDAR (EXAMS + HOLIDAYS + EVENTS + TIMETABLE CHANGES)
# =====================================================

@router.get("/calendar/unified")
def unified_calendar_feed(
    start_date: date,
    end_date: date,
    academic_year_id: int | None = None,
    academic_term_id: int | None = None,
    class_section_id: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER", "STUDENT", "PARENT", "NON_TEACHING_STAFF", "COORDINATOR"])),
):
    if end_date < start_date:
        raise HTTPException(400, "end_date must be after or equal to start_date")

    items: list[dict] = []

    holiday_q = db.query(Holiday).filter(Holiday.holiday_date >= start_date, Holiday.holiday_date <= end_date)
    if academic_year_id:
        holiday_q = holiday_q.filter(Holiday.academic_year_id == academic_year_id)
    for holiday in holiday_q.all():
        items.append(
            {
                "event_type": "HOLIDAY",
                "event_date": str(holiday.holiday_date),
                "title": holiday.name,
                "meta": {
                    "holiday_type": holiday.holiday_type,
                    "academic_year_id": holiday.academic_year_id,
                },
            }
        )

    exam_sql = """
        SELECT id, exam_name, exam_type, start_date, end_date, academic_year_id, academic_term_id, class_section_id, status
        FROM assessment_exams
        WHERE start_date <= :end_date
          AND end_date >= :start_date
          AND (:academic_year_id IS NULL OR academic_year_id = :academic_year_id)
          AND (:academic_term_id IS NULL OR academic_term_id = :academic_term_id)
          AND (:class_section_id IS NULL OR class_section_id = :class_section_id)
    """
    exam_rows = db.execute(
        text(exam_sql),
        {
            "start_date": start_date,
            "end_date": end_date,
            "academic_year_id": academic_year_id,
            "academic_term_id": academic_term_id,
            "class_section_id": class_section_id,
        },
    ).mappings().all()
    for exam in exam_rows:
        items.append(
            {
                "event_type": "EXAM",
                "event_date": str(exam["start_date"]),
                "title": exam["exam_name"],
                "meta": {
                    "exam_id": exam["id"],
                    "exam_type": exam["exam_type"],
                    "status": exam["status"],
                    "academic_term_id": exam["academic_term_id"],
                    "class_section_id": exam["class_section_id"],
                    "end_date": str(exam["end_date"]),
                },
            }
        )

    timetable_change_rows = db.execute(
        text(
            """
            SELECT id, action, entity, entity_id, performed_by, created_at
            FROM audit_logs
            WHERE entity IN ('TimetableEntry', 'TimetablePeriod', 'ClassSection')
              AND created_at::date BETWEEN :start_date AND :end_date
            ORDER BY created_at DESC
            LIMIT 500
            """
        ),
        {"start_date": start_date, "end_date": end_date},
    ).mappings().all()
    for row in timetable_change_rows:
        items.append(
            {
                "event_type": "TIMETABLE_CHANGE",
                "event_date": str(row["created_at"].date()) if row["created_at"] else None,
                "title": f"{row['action']} {row['entity']}",
                "meta": {
                    "audit_id": row["id"],
                    "entity_id": row["entity_id"],
                    "performed_by": row["performed_by"],
                },
            }
        )

    try:
        announcement_rows = db.execute(
            text(
                """
                SELECT id, title, announcement_date
                FROM announcements
                WHERE announcement_date BETWEEN :start_date AND :end_date
                ORDER BY announcement_date ASC
                """
            ),
            {"start_date": start_date, "end_date": end_date},
        ).mappings().all()
    except Exception:
        announcement_rows = []
    for row in announcement_rows:
        items.append(
            {
                "event_type": "EVENT",
                "event_date": str(row["announcement_date"]),
                "title": row["title"],
                "meta": {"announcement_id": row["id"]},
            }
        )

    items = sorted(items, key=lambda item: (item.get("event_date") or "", item.get("event_type") or ""))
    return {
        "from": str(start_date),
        "to": str(end_date),
        "count": len(items),
        "items": items,
    }


# =====================================================
# FINE-GRAINED SCOPING FOR TEACHING ASSIGNMENTS
# =====================================================

@router.get("/teaching-assignments/scoped")
def list_teaching_assignments_scoped(
    academic_year_id: int | None = None,
    class_section_id: int | None = None,
    department_id: int | None = None,
    scope: str = Query("all", pattern="^(all|class_teacher|subject_teacher)$"),
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER", "COORDINATOR"])),
):
    role = user.get("role", "")
    claims = user.get("claims") or {}
    query = (
        db.query(
            TeachingAssignment.id,
            TeachingAssignment.teacher_id,
            TeachingAssignment.class_section_id,
            TeachingAssignment.subject_id,
            TeachingAssignment.academic_year_id,
            ClassSection.class_teacher_id,
            Class.class_id,
            Class.department_id,
            Subject.subject_name,
            Subject.subject_code,
        )
        .join(ClassSection, ClassSection.id == TeachingAssignment.class_section_id)
        .join(Class, Class.class_id == ClassSection.class_id)
        .join(Subject, Subject.id == TeachingAssignment.subject_id)
    )

    if academic_year_id:
        query = query.filter(TeachingAssignment.academic_year_id == academic_year_id)
    if class_section_id:
        query = query.filter(TeachingAssignment.class_section_id == class_section_id)

    if role == "TEACHER":
        teacher_id = _resolve_teacher_id_for_user(db, user["user_id"])
        if not teacher_id:
            raise HTTPException(403, "Teacher profile not found")
        if scope == "class_teacher":
            query = query.filter(ClassSection.class_teacher_id == teacher_id)
        elif scope == "subject_teacher":
            query = query.filter(TeachingAssignment.teacher_id == teacher_id)
        else:
            query = query.filter(
                (TeachingAssignment.teacher_id == teacher_id)
                | (ClassSection.class_teacher_id == teacher_id)
            )
    elif role == "COORDINATOR":
        scoped_department_id = claims.get("department_id") or department_id
        if not scoped_department_id:
            raise HTTPException(400, "COORDINATOR requires department_id claim or query parameter")
        query = query.filter(Class.department_id == int(scoped_department_id))
    elif department_id:
        query = query.filter(Class.department_id == department_id)

    rows = query.order_by(TeachingAssignment.id.desc()).all()
    return {
        "count": len(rows),
        "items": [
            {
                "id": row.id,
                "teacher_id": row.teacher_id,
                "class_section_id": row.class_section_id,
                "subject_id": row.subject_id,
                "academic_year_id": row.academic_year_id,
                "subject_name": row.subject_name,
                "subject_code": row.subject_code,
                "department_id": row.department_id,
                "class_teacher_id": row.class_teacher_id,
            }
            for row in rows
        ],
    }


# =====================================================
# CONSENT / PRIVACY
# =====================================================

@router.post("/privacy/consents")
def upsert_parent_consent(
    data: ParentConsentUpsert,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    try:
        db.execute(
            text(
                """
                INSERT INTO parent_consents (
                    student_id, consent_type, granted, legal_basis, granted_by, expiry_date, notes
                ) VALUES (
                    :student_id, :consent_type, :granted, :legal_basis, :granted_by, :expiry_date, :notes
                )
                ON CONFLICT (student_id, consent_type)
                DO UPDATE SET
                    granted = EXCLUDED.granted,
                    legal_basis = EXCLUDED.legal_basis,
                    granted_by = EXCLUDED.granted_by,
                    expiry_date = EXCLUDED.expiry_date,
                    notes = EXCLUDED.notes,
                    updated_at = NOW()
                """
            ),
            {
                "student_id": data.student_id,
                "consent_type": data.consent_type,
                "granted": data.granted,
                "legal_basis": data.legal_basis,
                "granted_by": user["user_id"],
                "expiry_date": data.expiry_date,
                "notes": data.notes,
            },
        )
        log_action_detailed(
            db,
            action="UPSERT_CONSENT",
            entity="ParentConsent",
            entity_id=f"{data.student_id}:{data.consent_type}",
            user_id=user["user_id"],
            new_values=data.model_dump(),
        )
        db.commit()
        return {"message": "Consent upserted"}
    except Exception as exc:
        db.rollback()
        raise HTTPException(503, f"Consent table unavailable or write failed: {exc}")


@router.get("/privacy/consents/{student_id}")
def list_parent_consents(
    student_id: str,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR", "PARENT", "TEACHER"])),
):
    try:
        rows = db.execute(
            text(
                """
                SELECT student_id, consent_type, granted, legal_basis, granted_by, granted_at, expiry_date, notes, updated_at
                FROM parent_consents
                WHERE student_id = :student_id
                ORDER BY consent_type
                """
            ),
            {"student_id": student_id},
        ).mappings().all()
    except Exception as exc:
        raise HTTPException(503, f"Consent table unavailable: {exc}")
    return {"student_id": student_id, "count": len(rows), "items": [dict(r) for r in rows]}


@router.get("/privacy/students/{student_id}/masked")
def get_masked_student_view(
    student_id: str,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "TEACHER", "PARENT", "COORDINATOR"])),
):
    role = user.get("role", "")

    base = db.execute(
        text(
            """
            SELECT s.id AS student_id, s.full_name, s.admission_number,
                   ci.email, ci.contact_number, ci.current_address
            FROM students s
            LEFT JOIN student_contact_info ci ON ci.student_id = s.id
            WHERE s.id = :student_id
            """
        ),
        {"student_id": student_id},
    ).mappings().first()

    if not base:
        raise HTTPException(404, "Student not found")

    data = dict(base)
    if role in {"ADMIN", "SUPERADMIN", "COORDINATOR"}:
        return data

    if role == "TEACHER":
        data["email"] = None
        data["contact_number"] = None
        data["current_address"] = None
        return data

    if role == "PARENT":
        parent_id_row = db.execute(
            text("SELECT id FROM parents WHERE user_id = :user_id LIMIT 1"),
            {"user_id": user["user_id"]},
        ).first()
        if not parent_id_row:
            raise HTTPException(403, "Parent profile not found")

        relation = db.execute(
            text(
                """
                SELECT can_view_academics
                FROM student_parent_relationship
                WHERE student_id = :student_id AND parent_id = :parent_id
                """
            ),
            {"student_id": student_id, "parent_id": parent_id_row[0]},
        ).first()
        if not relation:
            raise HTTPException(403, "Parent is not linked to this student")

        can_view_academics = bool(relation[0])
        if not can_view_academics:
            data["admission_number"] = None
        data["email"] = None
        data["contact_number"] = None
        data["current_address"] = None
        return data

    return {
        "student_id": data["student_id"],
        "full_name": data["full_name"],
    }


# =====================================================
# DATA QUALITY WORKFLOWS
# =====================================================

@router.get("/data-quality/duplicates/students")
def list_student_duplicates(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    dup_adm = db.execute(
        text(
            """
            SELECT admission_number, ARRAY_AGG(id ORDER BY id) AS student_ids, COUNT(*) AS c
            FROM students
            WHERE admission_number IS NOT NULL AND admission_number <> ''
            GROUP BY admission_number
            HAVING COUNT(*) > 1
            """
        )
    ).mappings().all()

    dup_contact = db.execute(
        text(
            """
            SELECT ci.contact_number, ARRAY_AGG(s.id ORDER BY s.id) AS student_ids, COUNT(*) AS c
            FROM student_contact_info ci
            JOIN students s ON s.id = ci.student_id
            WHERE ci.contact_number IS NOT NULL AND ci.contact_number <> ''
            GROUP BY ci.contact_number
            HAVING COUNT(*) > 1
            """
        )
    ).mappings().all()

    return {
        "duplicate_admission_numbers": [dict(row) for row in dup_adm],
        "duplicate_contact_numbers": [dict(row) for row in dup_contact],
    }


@router.post("/data-quality/issues", status_code=201)
def create_data_quality_issue(
    data: DataQualityIssueCreate,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    try:
        row = db.execute(
            text(
                """
                INSERT INTO data_quality_issues (
                    issue_type, entity_name, entity_key, severity, details, status, raised_by
                ) VALUES (
                    :issue_type, :entity_name, :entity_key, :severity, :details, 'OPEN', :raised_by
                )
                RETURNING id
                """
            ),
            {
                "issue_type": data.issue_type,
                "entity_name": data.entity_name,
                "entity_key": data.entity_key,
                "severity": data.severity,
                "details": data.details,
                "raised_by": user["user_id"],
            },
        ).first()
        log_action_detailed(
            db,
            action="DATA_QUALITY_ISSUE_CREATE",
            entity="DataQualityIssue",
            entity_id=str(row[0]),
            user_id=user["user_id"],
            new_values=data.model_dump(),
        )
        db.commit()
        return {"issue_id": row[0], "message": "Data quality issue created"}
    except Exception as exc:
        db.rollback()
        raise HTTPException(503, f"Data quality table unavailable or write failed: {exc}")


@router.patch("/data-quality/issues/{issue_id}/resolve")
def resolve_data_quality_issue(
    issue_id: int,
    payload: DataQualityResolvePayload,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    result = db.execute(
        text(
            """
            UPDATE data_quality_issues
            SET status = 'RESOLVED',
                resolved_at = NOW(),
                resolved_by = :resolved_by,
                resolution_note = :resolution_note
            WHERE id = :issue_id
            """
        ),
        {
            "issue_id": issue_id,
            "resolved_by": user["user_id"],
            "resolution_note": payload.resolution_note,
        },
    )
    if result.rowcount == 0:
        db.rollback()
        raise HTTPException(404, "Data quality issue not found")

    log_action_detailed(
        db,
        action="DATA_QUALITY_ISSUE_RESOLVE",
        entity="DataQualityIssue",
        entity_id=str(issue_id),
        user_id=user["user_id"],
        new_values={"resolution_note": payload.resolution_note},
    )
    db.commit()
    return {"message": "Data quality issue resolved"}


# =====================================================
# GOVERNANCE: RETENTION + BACKUP DRILLS
# =====================================================

@router.get("/governance/retention-policies")
def list_retention_policies(
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN", "COORDINATOR"])),
):
    try:
        rows = db.execute(
            text(
                """
                SELECT id, data_domain, retention_days, legal_basis, active
                FROM data_retention_policies
                ORDER BY data_domain
                """
            )
        ).mappings().all()
    except Exception as exc:
        raise HTTPException(503, f"Retention policy table unavailable: {exc}")
    return {"count": len(rows), "items": [dict(r) for r in rows]}


@router.post("/governance/backup-drills", status_code=201)
def record_backup_drill(
    drill_date: date,
    restore_tested: bool,
    outcome: str,
    notes: str | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["ADMIN"])),
):
    try:
        row = db.execute(
            text(
                """
                INSERT INTO backup_restore_drills (drill_date, restore_tested, outcome, notes, performed_by)
                VALUES (:drill_date, :restore_tested, :outcome, :notes, :performed_by)
                RETURNING id
                """
            ),
            {
                "drill_date": drill_date,
                "restore_tested": restore_tested,
                "outcome": outcome,
                "notes": notes,
                "performed_by": user["user_id"],
            },
        ).first()
    except Exception as exc:
        raise HTTPException(503, f"Backup drill table unavailable: {exc}")

    log_action_detailed(
        db,
        action="BACKUP_DRILL_RECORD",
        entity="BackupRestoreDrill",
        entity_id=str(row[0]),
        user_id=user["user_id"],
        new_values={"drill_date": str(drill_date), "outcome": outcome, "restore_tested": restore_tested},
    )
    db.commit()
    return {"drill_id": row[0], "message": "Backup drill recorded"}
