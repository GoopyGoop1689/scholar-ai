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
    api_keys = relationship("UserApiKey", back_populates="owner", cascade="all, delete-orphan")


class Course(Base):
    __tablename__ = "courses"

    course_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    course_title = Column(String(255), nullable=False, index=True)
    target_complexity = Column(String(50), default="Intermediate")
    is_published = Column(Integer, default=0, index=True) # 1 for Community Library, 0 for private draft
    source_type = Column(String(30), default="self_made", index=True) # 'self_made' or 'community_saved'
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
    versions = relationship("ModuleVersion", back_populates="module", cascade="all, delete-orphan", order_by="ModuleVersion.version_number.desc()")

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


class UserApiKey(Base):
    """AES-256-GCM encrypted educator BYOK AI provider keys (Proposal Page 17)."""
    __tablename__ = "user_api_keys"

    key_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    provider = Column(String(50), nullable=False)  # 'gemini', 'groq', 'openrouter', 'openai', 'xai', 'perplexity'
    encrypted_key = Column(Text, nullable=False)   # 'aes256gcm$<base64(nonce+ciphertext)>'
    key_hint = Column(String(32), nullable=False)  # e.g. 'AIza...9f3K'
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    owner = relationship("User", back_populates="api_keys")

    __table_args__ = (
        Index("idx_user_provider_key", "user_id", "provider", unique=True),
    )


class ModuleVersion(Base):
    """Non-destructive version history snapshots for CourseModules (Proposal Page 15)."""
    __tablename__ = "module_versions"

    version_id = Column(Integer, primary_key=True, autoincrement=True)
    module_id = Column(Integer, ForeignKey("course_modules.module_id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False, default=1)
    change_summary = Column(String(255), nullable=False, default="Initial module snapshot")
    author_name = Column(String(120), nullable=False, default="Educator")
    module_title = Column(String(255), nullable=False)
    theory_content = Column(Text, nullable=False)
    practical_project = Column(Text, nullable=False)
    problem_scenario = Column(Text, nullable=False)
    questions_json = Column(Text, nullable=False)
    citations_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    module = relationship("CourseModule", back_populates="versions")

    __table_args__ = (
        Index("idx_module_version_num", "module_id", "version_number"),
    )


class GenerationCache(Base):
    """Validated curriculum cache enabling Safe Cached Fallback when all AI APIs exhaust retries (Proposal Pages 9 & 22)."""
    __tablename__ = "generation_cache"

    cache_id = Column(Integer, primary_key=True, autoincrement=True)
    topic_norm = Column(String(255), nullable=False, index=True)
    original_topic = Column(String(500), nullable=False)
    target_complexity = Column(String(50), nullable=False, default="Intermediate", index=True)
    module_json = Column(Text, nullable=False)
    provider_used = Column(String(120), nullable=False, default="default")
    model_used = Column(String(120), nullable=False, default="default")
    hit_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
