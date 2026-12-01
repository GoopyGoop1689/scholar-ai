import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Index
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    courses = relationship("Course", back_populates="creator", cascade="all, delete-orphan")


class Course(Base):
    __tablename__ = "courses"

    course_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    course_title = Column(String(255), nullable=False, index=True)
    target_complexity = Column(String(50), default="Intermediate")
    is_published = Column(Integer, default=0, index=True) # 1 for Community Library, 0 for private draft
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    creator = relationship("User", back_populates="courses")
    modules = relationship("CourseModule", back_populates="course", cascade="all, delete-orphan", order_by="CourseModule.sequence_order")


class CourseModule(Base):
    __tablename__ = "course_modules"

    module_id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    module_title = Column(String(255), nullable=False)
    sequence_order = Column(Integer, nullable=False, index=True) # Enables dynamic drag-and-drop ordering
    
    # 4 Scaffolding Tiers Stored Deterministically
    theory_content = Column(Text, nullable=False)      # JSON or formatted markdown
    practical_project = Column(Text, nullable=False)   # JSON structure
    problem_scenario = Column(Text, nullable=False)    # JSON structure
    quiz_type = Column(String(50), default="multiple_choice")
    questions_json = Column(Text, nullable=False)      # JSON array of 3+ assessment questions
    citations_json = Column(Text, nullable=True)       # JSON array of citations

    # Relationships
    course = relationship("Course", back_populates="modules")
    supplemental_assets = relationship("SupplementalAsset", back_populates="module", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_course_sequence", "course_id", "sequence_order"),
    )


class SupplementalAsset(Base):
    __tablename__ = "supplemental_assets"

    asset_id = Column(Integer, primary_key=True, autoincrement=True)
    module_id = Column(Integer, ForeignKey("course_modules.module_id"), nullable=False, index=True)
    asset_type = Column(String(50), nullable=False) # e.g. "flashcard", "slides", "lecture_script"
    generated_text = Column(Text, nullable=False)
    file_type = Column(String(50), default="markdown")

    # Relationships
    module = relationship("CourseModule", back_populates="supplemental_assets")
