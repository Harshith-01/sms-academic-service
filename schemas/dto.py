from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import date
from enum import Enum


# =====================================================
# STRICT BASE (Reject Unknown Fields)
# =====================================================
class StrictBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


# =====================================================
# ENUMS
# =====================================================
class StatusEnum(str, Enum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    INACTIVE = "INACTIVE"


# =====================================================
# ACADEMIC YEAR
# =====================================================
class AcademicYearCreate(StrictBase):
    year_label: str = Field(..., pattern=r"^\d{4}-\d{4}$", max_length=9)
    start_date: date
    end_date: date
    is_current: Optional[bool] = False


class AcademicYearUpdate(StrictBase):
    year_label: Optional[str] = Field(None, pattern=r"^\d{4}-\d{4}$", max_length=9)
    start_date: Optional[date]
    end_date: Optional[date]
    is_current: Optional[bool]


class AcademicYearOut(BaseModel):
    id: int
    year_label: str
    start_date: date
    end_date: date
    is_current: bool

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# DEPARTMENT
# =====================================================
class DepartmentCreate(StrictBase):
    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = Field(None, max_length=500)


class DepartmentUpdate(StrictBase):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    status: Optional[StatusEnum]


class DepartmentOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    status: str

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# CLASS
# =====================================================
class ClassCreate(StrictBase):
    class_number: int = Field(..., ge=1, le=20)
    department_id: int
    academic_year_id: int


class ClassUpdate(StrictBase):
    class_number: Optional[int] = Field(None, ge=1, le=20)
    department_id: Optional[int]
    academic_year_id: Optional[int]
    status: Optional[StatusEnum]


class ClassOut(BaseModel):
    class_id: int
    class_number: int
    department_id: Optional[int]
    academic_year_id: Optional[int]
    status: str

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# SECTION
# =====================================================
class SectionCreate(StrictBase):
    section_name: str = Field(..., min_length=1, max_length=50)


class SectionUpdate(StrictBase):
    section_name: Optional[str] = Field(None, min_length=1, max_length=50)


class SectionOut(BaseModel):
    section_id: int
    section_name: str

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# CLASS SECTION
# =====================================================
class ClassSectionCreate(StrictBase):
    class_id: int
    section_id: int
    academic_year_id: int
    capacity: int = Field(default=40, ge=1, le=200)
    room_number: Optional[str] = Field(None, max_length=20)


class ClassSectionUpdate(StrictBase):
    capacity: Optional[int] = Field(None, ge=1, le=200)
    room_number: Optional[str] = Field(None, max_length=20)
    status: Optional[StatusEnum]


class AssignClassTeacher(StrictBase):
    teacher_id: str = Field(..., min_length=2, max_length=20)


class ClassSectionOut(BaseModel):
    id: int
    class_id: int
    section_id: int
    academic_year_id: Optional[int]
    capacity: int
    room_number: Optional[str]
    status: str

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# SUBJECT
# =====================================================
class SubjectCreate(StrictBase):
    subject_name: str = Field(..., min_length=2, max_length=100)
    subject_code: str = Field(..., min_length=2, max_length=20)
    department_id: Optional[int]
    is_elective: Optional[bool] = False


class SubjectUpdate(StrictBase):
    subject_name: Optional[str] = Field(None, min_length=2, max_length=100)
    subject_code: Optional[str] = Field(None, min_length=2, max_length=20)
    department_id: Optional[int]
    is_elective: Optional[bool]
    status: Optional[StatusEnum]


class SubjectOut(BaseModel):
    id: int
    subject_name: str
    subject_code: str
    is_elective: bool
    status: str

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# CLASS SUBJECT
# =====================================================
class ClassSubjectCreate(StrictBase):
    subject_id: int
    is_mandatory: Optional[bool] = True


# =====================================================
# TEACHING ASSIGNMENT
# =====================================================
class TeachingAssignmentCreate(StrictBase):
    teacher_id: str = Field(..., min_length=2, max_length=20)
    class_section_id: int
    subject_id: int
    academic_year_id: int


class TeachingAssignmentOut(BaseModel):
    id: int
    teacher_id: str
    class_section_id: int
    subject_id: int
    academic_year_id: int

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# ELECTIVE GROUP
# =====================================================
class ElectiveGroupCreate(StrictBase):
    class_id: int
    group_name: str = Field(..., min_length=2, max_length=100)


class ElectiveGroupSubjectCreate(StrictBase):
    subject_id: int


# =====================================================
# STUDENT SUBJECT ENROLLMENT
# =====================================================
class StudentSubjectEnrollCreate(StrictBase):
    student_id: str = Field(..., min_length=2, max_length=20)
    subject_id: int
    academic_year_id: int
    class_section_id: int

# =====================================================
# STUDENT SUBJECT ENROLLMENT (READ DTO)
# =====================================================

class StudentSubjectEnrollmentOut(BaseModel):
    id: int
    student_id: str
    subject_id: int
    academic_year_id: int
    class_section_id: int

    model_config = ConfigDict(from_attributes=True)


# =====================================================
# ACADEMIC TERM
# =====================================================
class AcademicTermCreate(StrictBase):
    academic_year_id: int
    term_number: int = Field(..., ge=1, le=20)
    term_name: str = Field(..., min_length=2, max_length=50)
    start_date: date
    end_date: date
    is_current: Optional[bool] = False


class AcademicTermUpdate(StrictBase):
    term_number: Optional[int] = Field(None, ge=1, le=20)
    term_name: Optional[str] = Field(None, min_length=2, max_length=50)
    start_date: Optional[date]
    end_date: Optional[date]
    is_current: Optional[bool]


class AcademicTermOut(BaseModel):
    id: int
    academic_year_id: int
    term_number: int
    term_name: str
    start_date: date
    end_date: date
    is_current: bool

    model_config = ConfigDict(from_attributes=True)


class CurrentTermLookupOut(BaseModel):
    academic_year_id: int
    has_current_term: bool
    current_term: Optional[AcademicTermOut] = None


class AcademicStructureCheckpointOut(BaseModel):
    academic_year_id: int
    has_current_year: bool
    has_any_terms: bool
    has_current_term: bool
    term_count: int
    current_term: Optional[AcademicTermOut] = None
    module_flags: dict[str, bool]


# =====================================================
# STUDENT PROMOTION (bulk)
# =====================================================
class BulkPromotionCreate(StrictBase):
    source_class_section_id: int
    target_class_section_id: int
    new_semester_year: Optional[str] = Field(None, max_length=50)
    promotion_date: Optional[date] = None


# =====================================================
# SCHOOL SETTINGS
# =====================================================
class SchoolSettingsUpdate(StrictBase):
    school_name: Optional[str] = Field(None, max_length=200)
    school_code: Optional[str] = Field(None, max_length=50)
    address: Optional[str] = None
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=200)
    logo_url: Optional[str] = None
    timezone: Optional[str] = Field(None, max_length=60)
    academic_start_month: Optional[int] = Field(None, ge=1, le=12)
    working_days: Optional[list[str]] = None
    min_attendance_default: Optional[float] = Field(None, ge=0.0, le=100.0)
    grading_system_label: Optional[str] = None


# =====================================================
# HOLIDAYS
# =====================================================
class HolidayCreate(StrictBase):
    academic_year_id: Optional[int] = None
    holiday_date: date
    name: str = Field(..., max_length=150)
    holiday_type: str = Field(default="PUBLIC", max_length=30)


# =====================================================
# PROGRESSION ENGINE
# =====================================================
class ProgressionAction(str, Enum):
    PROMOTE = "PROMOTE"
    RETAIN = "RETAIN"
    TRANSFER = "TRANSFER"
    GRADUATE = "GRADUATE"
    ALUMNI_TRANSITION = "ALUMNI_TRANSITION"


class AcademicProgressionBulkCreate(StrictBase):
    action: ProgressionAction
    source_class_section_id: Optional[int] = None
    target_class_section_id: Optional[int] = None
    student_ids: Optional[list[str]] = None
    new_semester_year: Optional[str] = Field(None, max_length=50)
    effective_date: Optional[date] = None
    reason_code: Optional[str] = Field(None, max_length=80)
    notes: Optional[str] = Field(None, max_length=1000)


# =====================================================
# UNIFIED CALENDAR
# =====================================================
class UnifiedCalendarQuery(StrictBase):
    start_date: date
    end_date: date
    academic_year_id: Optional[int] = None
    academic_term_id: Optional[int] = None
    class_section_id: Optional[int] = None


# =====================================================
# CONSENT / PRIVACY
# =====================================================
class ParentConsentUpsert(StrictBase):
    student_id: str = Field(..., min_length=2, max_length=20)
    consent_type: str = Field(..., min_length=2, max_length=60)
    granted: bool
    legal_basis: Optional[str] = Field(None, max_length=60)
    expiry_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=500)


# =====================================================
# DATA QUALITY
# =====================================================
class DataQualityIssueCreate(StrictBase):
    issue_type: str = Field(..., min_length=2, max_length=60)
    entity_name: str = Field(..., min_length=2, max_length=80)
    entity_key: str = Field(..., min_length=1, max_length=200)
    severity: str = Field(default="MEDIUM", max_length=20)
    details: Optional[str] = Field(None, max_length=2000)


class DataQualityResolvePayload(StrictBase):
    resolution_note: Optional[str] = Field(None, max_length=1000)