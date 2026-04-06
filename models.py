from sqlalchemy import Column, Integer, String, DateTime, Float, Boolean, Text, ForeignKey, Enum, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime
import enum

Base = declarative_base()


class SubscriptionTier(str, enum.Enum):
    STARTER = "starter"
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"


class MessageChannel(str, enum.Enum):
    WHATSAPP = "whatsapp"
    FACEBOOK = "facebook"
    EMAIL = "email"


class MessageDirection(str, enum.Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class JobStatus(str, enum.Enum):
    INQUIRY = "inquiry"
    QUOTED = "quoted"
    BOOKED = "booked"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Trader(Base):
    """Trade business owner using the platform"""
    __tablename__ = "traders"

    id = Column(Integer, primary_key=True, index=True)
    business_name = Column(String(255), nullable=False)
    trade_type = Column(String(100))  # plumber, electrician, builder, etc.
    email = Column(String(255), unique=True, nullable=False, index=True)
    phone = Column(String(50))
    hashed_password = Column(String(255), nullable=False)
    
    # Subscription
    subscription_tier = Column(Enum(SubscriptionTier), default=SubscriptionTier.STARTER)
    stripe_customer_id = Column(String(255), unique=True)
    subscription_active = Column(Boolean, default=True)
    trial_ends_at = Column(DateTime, nullable=True)
    
    # Business Context (RAG data)
    pricing_rules = Column(JSON)  # Structured pricing data
    service_area = Column(JSON)  # Postcodes/areas served
    business_hours = Column(JSON)  # Operating hours
    quote_templates = Column(JSON)  # Template responses
    
    # Channel Integration Keys
    whatsapp_api_key = Column(String(255), nullable=True)
    whatsapp_phone_number = Column(String(50), nullable=True)
    facebook_page_id = Column(String(255), nullable=True)
    facebook_access_token = Column(Text, nullable=True)
    email_address = Column(String(255), nullable=True)
    
    # AI Preferences
    ai_provider = Column(String(50), default="openai")  # openai or anthropic
    system_instructions = Column(Text)  # Custom instructions for AI
    
    # GDPR
    data_consent_given = Column(Boolean, default=False)
    data_consent_date = Column(DateTime, nullable=True)
    gdpr_agreed = Column(Boolean, default=False)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    
    # Relationships
    customers = relationship("Customer", back_populates="trader", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="trader", cascade="all, delete-orphan")
    jobs = relationship("Job", back_populates="trader", cascade="all, delete-orphan")


class Customer(Base):
    """End customer who messages the trader"""
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    trader_id = Column(Integer, ForeignKey("traders.id"), nullable=False)
    
    # Customer identification
    name = Column(String(255))
    phone = Column(String(50))
    email = Column(String(255))
    
    # Channel-specific IDs
    whatsapp_id = Column(String(255), nullable=True)  # WhatsApp sender ID
    facebook_id = Column(String(255), nullable=True)  # Facebook sender ID
    
    # Location
    address = Column(Text)
    postcode = Column(String(20))
    
    # History tracking (for RAG context)
    total_jobs = Column(Integer, default=0)
    total_spent = Column(Float, default=0.0)
    
    # Metadata
    first_contact = Column(DateTime, default=datetime.utcnow)
    last_contact = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    trader = relationship("Trader", back_populates="customers")
    messages = relationship("Message", back_populates="customer", cascade="all, delete-orphan")
    jobs = relationship("Job", back_populates="customer", cascade="all, delete-orphan")


class Message(Base):
    """Complete message record - inbound and outbound"""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    trader_id = Column(Integer, ForeignKey("traders.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    
    # Message details
    channel = Column(Enum(MessageChannel), nullable=False)
    direction = Column(Enum(MessageDirection), nullable=False)
    content = Column(Text, nullable=False)
    
    # Media attachments
    images = Column(JSON)  # Array of image URLs/paths
    attachments = Column(JSON)  # Other file attachments
    
    # Channel-specific metadata
    platform_message_id = Column(String(255))  # WhatsApp/FB message ID
    sender_platform_id = Column(String(255))  # Platform-specific sender ID
    
    # AI involvement
    ai_suggested = Column(Boolean, default=False)
    ai_draft = Column(Text, nullable=True)  # What AI suggested
    ai_provider = Column(String(50), nullable=True)
    ai_tokens_used = Column(Integer, default=0)
    ai_processing_time_ms = Column(Integer, nullable=True)
    
    # Trader action (only for outbound)
    trader_edited_ai = Column(Boolean, default=False)  # Did trader modify AI draft?
    manual_reply = Column(Boolean, default=False)  # Trader typed from scratch?
    
    # Status
    read_by_trader = Column(Boolean, default=False)  # For inbound messages
    read_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    sent_at = Column(DateTime, nullable=True)
    
    # Relationships
    trader = relationship("Trader", back_populates="messages")
    customer = relationship("Customer", back_populates="messages")
    job = relationship("Job", back_populates="messages")


class Job(Base):
    """Job/project tracking"""
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    trader_id = Column(Integer, ForeignKey("traders.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    
    # Job details
    title = Column(String(255), nullable=False)
    description = Column(Text)
    job_type = Column(String(100))  # emergency, scheduled, quote_request, etc.
    urgency = Column(String(50))  # urgent, normal, flexible
    
    # Pricing
    quoted_price = Column(Float, nullable=True)
    final_price = Column(Float, nullable=True)
    quote_sent_at = Column(DateTime, nullable=True)
    quote_accepted_at = Column(DateTime, nullable=True)
    
    # Scheduling
    scheduled_date = Column(DateTime, nullable=True)
    completed_date = Column(DateTime, nullable=True)
    
    # Status
    status = Column(Enum(JobStatus), default=JobStatus.INQUIRY)
    won = Column(Boolean, nullable=True)  # True=won, False=lost, None=pending
    
    # Outcome tracking (CRITICAL for Stage 5 fine-tuning)
    customer_replied = Column(Boolean, default=False)
    response_time_minutes = Column(Integer, nullable=True)
    conversion_reason = Column(Text, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    trader = relationship("Trader", back_populates="jobs")
    customer = relationship("Customer", back_populates="jobs")
    messages = relationship("Message", back_populates="job", cascade="all, delete-orphan")


class RAGContext(Base):
    """
    Precomputed RAG context for faster AI responses
    This stores frequently accessed context to avoid repeated queries
    """
    __tablename__ = "rag_context"
    
    id = Column(Integer, primary_key=True, index=True)
    trader_id = Column(Integer, ForeignKey("traders.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    
    context_type = Column(String(50))  # pricing, past_jobs, customer_history
    context_data = Column(JSON)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
