from datetime import datetime
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from backend.database import Base


class UserMaster(Base):
    __tablename__ = "User_Master"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False)
    status = Column(String(20), nullable=False, default="Active")
    patient_id = Column(String(20), ForeignKey("Patient_Master.patient_id"), unique=True, nullable=True)

    patient = relationship("PatientMaster", back_populates="user")


class PatientMaster(Base):
    __tablename__ = "Patient_Master"

    patient_id = Column(String(20), primary_key=True)
    name = Column(String(100), nullable=False, index=True)
    age = Column(Integer, nullable=False)
    gender = Column(String(20), nullable=False)
    phone = Column(String(10), nullable=False, index=True)
    address = Column(String(255), nullable=False)

    user = relationship("UserMaster", back_populates="patient", uselist=False)
    orders = relationship("OrderMaster", back_populates="patient")


class TestCatalog(Base):
    __tablename__ = "Test_Catalog"

    test_id = Column(String(20), primary_key=True)
    test_name = Column(String(120), unique=True, nullable=False, index=True)
    price = Column(Float, nullable=False)
    sample_type = Column(String(50), nullable=False)
    ref_min = Column(Float, nullable=False)
    ref_max = Column(Float, nullable=False)
    unit = Column(String(30), nullable=False)


class DoctorMaster(Base):
    __tablename__ = "Doctor_Master"

    doctor_id = Column(String(20), primary_key=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    specialization = Column(String(100), nullable=False)
    phone = Column(String(15), nullable=False)

    orders = relationship("OrderMaster", back_populates="doctor")


class OrderMaster(Base):
    __tablename__ = "Order_Master"

    order_id = Column(String(20), primary_key=True)
    patient_id = Column(String(20), ForeignKey("Patient_Master.patient_id"), nullable=False)
    doctor_id = Column(String(20), ForeignKey("Doctor_Master.doctor_id"), nullable=True)
    order_date = Column(DateTime, nullable=False, default=datetime.now)
    total_cost = Column(Float, nullable=False)
    status = Column(String(30), nullable=False, default="Ordered")
    collection_type = Column(String(30), nullable=False, default="Lab Visit")
    preferred_date = Column(Date, nullable=True)
    preferred_slot = Column(String(30), nullable=True)
    booked_by = Column(String(20), nullable=False, default="Staff")

    patient = relationship("PatientMaster", back_populates="orders")
    doctor = relationship("DoctorMaster", back_populates="orders")
    items = relationship("OrderItems", back_populates="order", cascade="all, delete-orphan")
    samples = relationship("SampleMaster", back_populates="order", cascade="all, delete-orphan")
    results = relationship("ResultMaster", back_populates="order", cascade="all, delete-orphan")
    billing = relationship("BillingMaster", back_populates="order", uselist=False, cascade="all, delete-orphan")


class OrderItems(Base):
    __tablename__ = "Order_Items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(20), ForeignKey("Order_Master.order_id", ondelete="CASCADE"), nullable=False)
    test_id = Column(String(20), ForeignKey("Test_Catalog.test_id"), nullable=False)

    order = relationship("OrderMaster", back_populates="items")
    test = relationship("TestCatalog")


class SampleMaster(Base):
    __tablename__ = "Sample_Master"

    sample_id = Column(String(20), primary_key=True)
    order_id = Column(String(20), ForeignKey("Order_Master.order_id", ondelete="CASCADE"), nullable=False)
    sample_type = Column(String(50), nullable=False)
    collection_time = Column(DateTime, nullable=False, default=datetime.now)
    status = Column(String(30), nullable=False, default="Collected")

    order = relationship("OrderMaster", back_populates="samples")


class ResultMaster(Base):
    __tablename__ = "Result_Master"

    result_id = Column(String(20), primary_key=True)
    sample_id = Column(String(20), ForeignKey("Sample_Master.sample_id"), nullable=False)
    order_id = Column(String(20), ForeignKey("Order_Master.order_id", ondelete="CASCADE"), nullable=False)
    test_id = Column(String(20), ForeignKey("Test_Catalog.test_id"), nullable=False)
    result_value = Column(Float, nullable=False)
    flag = Column(String(15), nullable=False)
    approval_status = Column(String(20), nullable=False, default="Pending")
    approved_by = Column(Integer, ForeignKey("User_Master.user_id"), nullable=True)
    approval_date = Column(DateTime, nullable=True)

    order = relationship("OrderMaster", back_populates="results")
    sample = relationship("SampleMaster")
    test = relationship("TestCatalog")
    approver = relationship("UserMaster")


class BillingMaster(Base):
    __tablename__ = "Billing_Master"

    invoice_id = Column(String(20), primary_key=True)
    order_id = Column(String(20), ForeignKey("Order_Master.order_id"), unique=True, nullable=False)
    amount = Column(Float, nullable=False)
    amount_paid = Column(Float, nullable=False, default=0.0)
    payment_mode = Column(String(20), nullable=True)
    payment_status = Column(String(20), nullable=False, default="Unpaid")
    invoice_date = Column(DateTime, nullable=False, default=datetime.now)

    order = relationship("OrderMaster", back_populates="billing")


class AuditLog(Base):
    __tablename__ = "Audit_Log"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, nullable=False, default=datetime.now, index=True)
    user_id = Column(Integer, nullable=True)
    username = Column(String(50), nullable=False, index=True)
    role = Column(String(30), nullable=True)
    action = Column(String(60), nullable=False, index=True)
    entity_type = Column(String(50), nullable=True, index=True)
    entity_id = Column(String(60), nullable=True)
    details = Column(String(500), nullable=True)
    success = Column(Boolean, nullable=False, default=True, index=True)
