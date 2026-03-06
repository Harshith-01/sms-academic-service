

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import and_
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
    AuditLog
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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Academic year already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate academic year")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Academic term already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate term number for this academic year")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Department already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate department")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Class already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate class")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Section already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate section name")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Class-section already exists for this year")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Update failed")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Subject code already exists")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate subject code")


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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate teaching assignment")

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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Already enrolled for this year")
    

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

    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Subject already assigned to class")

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
