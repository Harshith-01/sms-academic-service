from sqlalchemy import (
    Column, Integer, String, Boolean,
    ForeignKey, TIMESTAMP, Date, Text,
    UniqueConstraint, Numeric
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from core.database import Base
from sqlalchemy import Index
from sqlalchemy import text as sql_text

# =====================================================
# ACADEMIC YEARS
# =====================================================
class AcademicYear(Base):
    __tablename__ = "academic_years"

    id = Column(Integer, primary_key=True)
    year_label = Column(String(20), unique=True, nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    is_current = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP, server_default=func.now())


# =====================================================
# ACADEMIC TERMS
# =====================================================
class AcademicTerm(Base):
    __tablename__ = "academic_terms"

    id = Column(Integer, primary_key=True)
    academic_year_id = Column(
        Integer,
        ForeignKey("academic_years.id", ondelete="CASCADE"),
        nullable=False
    )
    term_number = Column(Integer, nullable=False)
    term_name = Column(String(50), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    is_current = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("academic_year_id", "term_number", name="unique_term_per_year"),
        Index("idx_term_year", "academic_year_id"),
        Index(
            "unique_current_term_per_year",
            "academic_year_id",
            unique=True,
            postgresql_where=sql_text("is_current = true")
        ),
    )

    academic_year = relationship("AcademicYear")


# =====================================================
# DEPARTMENTS
# =====================================================
class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(Text)
    status = Column(String(20), default="ACTIVE")
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now())


# =====================================================
# CLASSES
# =====================================================
class Class(Base):
    __tablename__ = "classes"

    class_id = Column(Integer, primary_key=True)
    class_number = Column(Integer, nullable=False)

    department_id = Column(Integer, ForeignKey("departments.id"))
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"))
    status = Column(String(20), default="ACTIVE")
    created_at = Column(TIMESTAMP, server_default=func.now())

    department = relationship("Department")
    academic_year = relationship("AcademicYear")


# =====================================================
# SECTIONS
# =====================================================
class Section(Base):
    __tablename__ = "sections"

    section_id = Column(Integer, primary_key=True)
    section_name = Column(String(50), unique=True, nullable=False)


# =====================================================
# CLASS SECTIONS
# =====================================================
class ClassSection(Base):
    __tablename__ = "class_sections"

    id = Column(Integer, primary_key=True)

    class_id = Column(
        Integer,
        ForeignKey("classes.class_id", ondelete="CASCADE"),
        nullable=False
    )

    section_id = Column(
        Integer,
        ForeignKey("sections.section_id", ondelete="CASCADE"),
        nullable=False
    )

    academic_year_id = Column(
        Integer,
        ForeignKey("academic_years.id")
    )

    class_teacher_id = Column(
        String(20),
        ForeignKey("teachers.id", ondelete="SET NULL")
    )

    room_number = Column(String(20))

    capacity = Column(Integer, default=40)
    status = Column(String(20), default="ACTIVE")

    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "section_id",
            "academic_year_id",
            name="unique_class_section_year"
        ),
    )

    class_obj = relationship("Class")
    section = relationship("Section")
    academic_year = relationship("AcademicYear")


# =====================================================
# SUBJECTS
# =====================================================
class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True)
    subject_name = Column(String(100), nullable=False)
    subject_code = Column(String(20), unique=True, nullable=False)

    department_id = Column(Integer, ForeignKey("departments.id"))
    is_elective = Column(Boolean, default=False)
    status = Column(String(20), default="ACTIVE")

    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now())

    department = relationship("Department")


# =====================================================
# CLASS SUBJECT MAPPING
# =====================================================
class ClassSubject(Base):
    __tablename__ = "class_subjects"

    id = Column(Integer, primary_key=True)

    class_id = Column(
        Integer,
        ForeignKey("classes.class_id", ondelete="CASCADE"),
        nullable=False
    )

    subject_id = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False
    )

    is_mandatory = Column(Boolean, default=True)

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "subject_id",
            name="unique_class_subject"
        ),
    )

    class_obj = relationship("Class")
    subject = relationship("Subject")


# =====================================================
# TEACHING ASSIGNMENTS
# =====================================================
class TeachingAssignment(Base):
    __tablename__ = "teaching_assignments"

    id = Column(Integer, primary_key=True)

    teacher_id = Column(String(20), nullable=False)

    class_section_id = Column(
        Integer,
        ForeignKey("class_sections.id", ondelete="CASCADE"),
        nullable=False
    )

    subject_id = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False
    )

    academic_year_id = Column(
        Integer,
        ForeignKey("academic_years.id"),
        nullable=False
    )

    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "teacher_id",
            "class_section_id",
            "subject_id",
            "academic_year_id",
            name="unique_teaching_assignment"
        ),
    )

    class_section = relationship("ClassSection")
    subject = relationship("Subject")
    academic_year = relationship("AcademicYear")


# =====================================================
# ELECTIVE GROUPS
# =====================================================
class ElectiveGroup(Base):
    __tablename__ = "elective_groups"

    id = Column(Integer, primary_key=True)

    class_id = Column(
        Integer,
        ForeignKey("classes.class_id", ondelete="CASCADE"),
        nullable=False
    )

    group_name = Column(String(100), nullable=False)

    created_at = Column(TIMESTAMP, server_default=func.now())

    class_obj = relationship("Class")


class ElectiveGroupSubject(Base):
    __tablename__ = "elective_group_subjects"

    id = Column(Integer, primary_key=True)

    group_id = Column(
        Integer,
        ForeignKey("elective_groups.id", ondelete="CASCADE")
    )

    subject_id = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE")
    )

    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "subject_id",
            name="unique_group_subject"
        ),
    )

    group = relationship("ElectiveGroup")
    subject = relationship("Subject")


# =====================================================
# STUDENT SUBJECT ENROLLMENT
# =====================================================
class StudentSubjectEnrollment(Base):
    __tablename__ = "student_subject_enrollments"

    id = Column(Integer, primary_key=True)

    student_id = Column(String(20), nullable=False)

    subject_id = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False
    )

    academic_year_id = Column(
        Integer,
        ForeignKey("academic_years.id"),
        nullable=False
    )

    class_section_id = Column(
        Integer,
        ForeignKey("class_sections.id", ondelete="CASCADE"),
        nullable=False
    )

    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "subject_id",
            "academic_year_id",
            name="unique_student_subject_year"
        ),
        Index("idx_enrollment_section", "class_section_id"),
        Index("idx_enrollment_student", "student_id"),
    )

    subject = relationship("Subject")
    academic_year = relationship("AcademicYear")
    class_section = relationship("ClassSection")


# =====================================================
# AUDIT LOGS
# =====================================================
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    action = Column(String(50), nullable=False)
    entity = Column(String(100), nullable=False)
    entity_id = Column(String(50), nullable=False)
    performed_by = Column(String(50), nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        Index("idx_audit_entity", "entity"),
        Index("idx_audit_performed_by", "performed_by"),
    )


# =====================================================
# TEACHERS (Reference only for FK resolution)
# =====================================================
class Teacher(Base):
    __tablename__ = "teachers"

    id = Column(String(20), primary_key=True)


# =====================================================
# STUDENT ACADEMIC INFO
# =====================================================
class StudentAcademicInfo(Base):
    __tablename__ = "student_academic_info"

    id = Column(Integer, primary_key=True)
    student_id = Column(String(20), nullable=False)
    program_name = Column(String(150))
    department = Column(String(150))
    semester_year = Column(String(50))
    enrollment_date = Column(Date)
    previous_college = Column(String(150))
    previous_marks = Column(String(50))
    academic_status = Column(String(50))
    updated_at = Column(TIMESTAMP, server_default=func.now())
    is_current = Column(Boolean, default=True)
    class_section_id = Column(Integer, ForeignKey("class_sections.id", ondelete="SET NULL"))

    __table_args__ = (
        Index("idx_academic_student_id", "student_id"),
        Index("idx_student_academic_current", "class_section_id", "is_current"),
        Index(
            "unique_current_academic",
            "student_id",
            unique=True,
            postgresql_where=sql_text("is_current = true"),
        ),
    )

    class_section = relationship("ClassSection")


# =====================================================
# SCHOOL SETTINGS (singleton, id=1)
# =====================================================
class SchoolSettings(Base):
    __tablename__ = "school_settings"

    id = Column(Integer, primary_key=True, default=1)
    school_name = Column(String(200), nullable=False, default="My School")
    school_code = Column(String(50))
    address = Column(Text)
    phone = Column(String(20))
    email = Column(String(200))
    logo_url = Column(Text)
    timezone = Column(String(60), nullable=False, default="UTC")
    academic_start_month = Column(Integer, default=9)
    working_days = Column(JSONB)
    min_attendance_default = Column(Numeric(5, 2), default=75.0)
    grading_system_label = Column(String(100))
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(20), ForeignKey("users.id", ondelete="SET NULL"))


# =====================================================
# USERS (reference for FK resolution)
# =====================================================
class UserRef(Base):
    __tablename__ = "users"
    __table_args__ = {"extend_existing": True}

    id = Column(String(20), primary_key=True)


# =====================================================
# HOLIDAYS
# =====================================================
class Holiday(Base):
    __tablename__ = "holidays"

    id = Column(Integer, primary_key=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id", ondelete="CASCADE"))
    holiday_date = Column(Date, nullable=False)
    name = Column(String(150), nullable=False)
    holiday_type = Column(String(30), nullable=False, default="PUBLIC")
    created_by = Column(String(20), ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(TIMESTAMP, server_default=func.now())

    academic_year = relationship("AcademicYear")