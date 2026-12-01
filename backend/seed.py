from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from backend.auth import hash_password
from backend.models import (
    BillingMaster,
    DoctorMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    ResultMaster,
    SampleMaster,
    TestCatalog,
    UserMaster,
)


def seed_database(db: Session) -> None:
    """Populate initial patients, users, test catalog, doctors, and sample orders if empty."""
    if db.query(UserMaster).first() is not None:
        return

    # 1. Seed 5 Patients first (so Patient users can reference Patient_Master)
    patients = [
        PatientMaster(
            patient_id="PAT-0001",
            name="Aarav Mehta",
            age=34,
            gender="Male",
            phone="9876543210",
            address="14 MG Road, Bengaluru",
        ),
        PatientMaster(
            patient_id="PAT-0002",
            name="Sneha Iyer",
            age=28,
            gender="Female",
            phone="9823456789",
            address="22 Park Street, Kolkata",
        ),
        PatientMaster(
            patient_id="PAT-0003",
            name="Rajesh Verma",
            age=52,
            gender="Male",
            phone="9911223344",
            address="88 Civil Lines, Jaipur",
        ),
        PatientMaster(
            patient_id="PAT-0004",
            name="Meera Deshmukh",
            age=45,
            gender="Female",
            phone="9765432109",
            address="5 FC Road, Pune",
        ),
        PatientMaster(
            patient_id="PAT-0005",
            name="Kabir Malhotra",
            age=61,
            gender="Male",
            phone="9810011223",
            address="103 Sector 18, Noida",
        ),
    ]
    db.add_all(patients)
    db.flush()

    # 2. Seed Users (staff + Patient portal demo accounts)
    users = [
        UserMaster(
            name="System Administrator",
            username="admin",
            password_hash=hash_password("admin123"),
            role="Admin",
            status="Active",
            patient_id=None,
        ),
        UserMaster(
            name="Rohan Kulkarni",
            username="tech",
            password_hash=hash_password("tech123"),
            role="Lab Technician",
            status="Active",
            patient_id=None,
        ),
        UserMaster(
            name="Dr. Ananya Sharma",
            username="doctor",
            password_hash=hash_password("doctor123"),
            role="Doctor",
            status="Active",
            patient_id=None,
        ),
        UserMaster(
            name="Aarav Mehta",
            username="patient1",
            password_hash=hash_password("patient123"),
            role="Patient",
            status="Active",
            patient_id="PAT-0001",
        ),
        UserMaster(
            name="Sneha Iyer",
            username="patient2",
            password_hash=hash_password("patient123"),
            role="Patient",
            status="Active",
            patient_id="PAT-0002",
        ),
        UserMaster(
            name="Rajesh Verma",
            username="patient3",
            password_hash=hash_password("patient123"),
            role="Patient",
            status="Active",
            patient_id="PAT-0003",
        ),
    ]
    db.add_all(users)
    db.flush()
    doctor_user = users[2]

    # 3. Seed 18 Common Diagnostic Tests (INR)
    tests_data = [
        ("TST-0001", "CBC - Hemoglobin", 250.0, "Blood", 12.0, 17.5, "g/dL"),
        ("TST-0002", "CBC - WBC Count", 200.0, "Blood", 4000.0, 11000.0, "cells/uL"),
        ("TST-0003", "CBC - Platelet Count", 220.0, "Blood", 150000.0, 450000.0, "cells/uL"),
        ("TST-0004", "Blood Glucose Fasting", 150.0, "Blood", 70.0, 100.0, "mg/dL"),
        ("TST-0005", "Blood Glucose Postprandial", 160.0, "Blood", 70.0, 140.0, "mg/dL"),
        ("TST-0006", "HbA1c (Glycated Hemoglobin)", 550.0, "Blood", 4.0, 5.6, "%"),
        ("TST-0007", "Total Cholesterol", 350.0, "Blood", 125.0, 200.0, "mg/dL"),
        ("TST-0008", "Serum Triglycerides", 350.0, "Blood", 50.0, 150.0, "mg/dL"),
        ("TST-0009", "HDL Cholesterol", 380.0, "Blood", 40.0, 60.0, "mg/dL"),
        ("TST-0010", "LDL Cholesterol", 400.0, "Blood", 50.0, 100.0, "mg/dL"),
        ("TST-0011", "Serum Creatinine", 280.0, "Blood", 0.7, 1.3, "mg/dL"),
        ("TST-0012", "Blood Urea Nitrogen (BUN)", 260.0, "Blood", 7.0, 20.0, "mg/dL"),
        ("TST-0013", "SGOT / AST", 300.0, "Blood", 10.0, 40.0, "U/L"),
        ("TST-0014", "SGPT / ALT", 300.0, "Blood", 7.0, 56.0, "U/L"),
        ("TST-0015", "Thyroid Stimulating Hormone (TSH)", 450.0, "Blood", 0.4, 4.0, "mIU/L"),
        ("TST-0016", "Urine Routine - pH", 180.0, "Urine", 4.5, 8.0, "pH"),
        ("TST-0017", "Vitamin D (25-OH)", 1200.0, "Blood", 30.0, 100.0, "ng/mL"),
        ("TST-0018", "Serum Uric Acid", 320.0, "Blood", 3.5, 7.2, "mg/dL"),
    ]
    tests = {}
    for tid, name, price, stype, rmin, rmax, unit in tests_data:
        t = TestCatalog(
            test_id=tid,
            test_name=name,
            price=price,
            sample_type=stype,
            ref_min=rmin,
            ref_max=rmax,
            unit=unit,
        )
        tests[tid] = t
        db.add(t)

    # 4. Seed 3 Referring Doctors
    doctors = [
        DoctorMaster(
            doctor_id="DOC-0001",
            name="Dr. Vikram Rao",
            specialization="Internal Medicine",
            phone="9845012345",
        ),
        DoctorMaster(
            doctor_id="DOC-0002",
            name="Dr. Nandini Bose",
            specialization="Endocrinology",
            phone="9830098765",
        ),
        DoctorMaster(
            doctor_id="DOC-0003",
            name="Dr. Suresh Menon",
            specialization="Cardiology",
            phone="9847055667",
        ),
    ]
    db.add_all(doctors)
    db.flush()

    now = datetime.now()

    # 5. Seed Orders across all workflow statuses (with auto-created invoices)
    # ORD-0001 (PAT-0001 / patient1): Completed (2 days ago) - Approved results & Paid invoice
    o1_tests = ["TST-0001", "TST-0004", "TST-0007"]
    o1_cost = sum(tests[t].price for t in o1_tests)
    o1_date = now - timedelta(days=2)
    db.add(
        OrderMaster(
            order_id="ORD-0001",
            patient_id="PAT-0001",
            doctor_id="DOC-0001",
            order_date=o1_date,
            total_cost=o1_cost,
            status="Completed",
        )
    )
    for tid in o1_tests:
        db.add(OrderItems(order_id="ORD-0001", test_id=tid))
    db.add(
        SampleMaster(
            sample_id="SMP-0001",
            order_id="ORD-0001",
            sample_type="Blood",
            collection_time=o1_date + timedelta(minutes=25),
            status="Completed",
        )
    )
    db.add_all(
        [
            ResultMaster(
                result_id="RES-0001",
                sample_id="SMP-0001",
                order_id="ORD-0001",
                test_id="TST-0001",
                result_value=14.2,
                flag="Normal",
                approval_status="Approved",
                approved_by=doctor_user.user_id,
                approval_date=o1_date + timedelta(hours=3),
            ),
            ResultMaster(
                result_id="RES-0002",
                sample_id="SMP-0001",
                order_id="ORD-0001",
                test_id="TST-0004",
                result_value=118.0,
                flag="High",
                approval_status="Approved",
                approved_by=doctor_user.user_id,
                approval_date=o1_date + timedelta(hours=3),
            ),
            ResultMaster(
                result_id="RES-0003",
                sample_id="SMP-0001",
                order_id="ORD-0001",
                test_id="TST-0007",
                result_value=185.0,
                flag="Normal",
                approval_status="Approved",
                approved_by=doctor_user.user_id,
                approval_date=o1_date + timedelta(hours=3),
            ),
        ]
    )
    db.add(
        BillingMaster(
            invoice_id="INV-0001",
            order_id="ORD-0001",
            amount=o1_cost,
            amount_paid=o1_cost,
            payment_mode="UPI",
            payment_status="Paid",
            invoice_date=o1_date + timedelta(minutes=10),
        )
    )

    # ORD-0002 (PAT-0002 / patient2): Approved (1 day ago) - Approved results & Partial invoice
    o2_tests = ["TST-0006", "TST-0015"]
    o2_cost = sum(tests[t].price for t in o2_tests)
    o2_date = now - timedelta(days=1)
    db.add(
        OrderMaster(
            order_id="ORD-0002",
            patient_id="PAT-0002",
            doctor_id="DOC-0002",
            order_date=o2_date,
            total_cost=o2_cost,
            status="Approved",
        )
    )
    for tid in o2_tests:
        db.add(OrderItems(order_id="ORD-0002", test_id=tid))
    db.add(
        SampleMaster(
            sample_id="SMP-0002",
            order_id="ORD-0002",
            sample_type="Blood",
            collection_time=o2_date + timedelta(minutes=20),
            status="Completed",
        )
    )
    db.add_all(
        [
            ResultMaster(
                result_id="RES-0004",
                sample_id="SMP-0002",
                order_id="ORD-0002",
                test_id="TST-0006",
                result_value=6.4,
                flag="High",
                approval_status="Approved",
                approved_by=doctor_user.user_id,
                approval_date=o2_date + timedelta(hours=4),
            ),
            ResultMaster(
                result_id="RES-0005",
                sample_id="SMP-0002",
                order_id="ORD-0002",
                test_id="TST-0015",
                result_value=2.1,
                flag="Normal",
                approval_status="Approved",
                approved_by=doctor_user.user_id,
                approval_date=o2_date + timedelta(hours=4),
            ),
        ]
    )
    db.add(
        BillingMaster(
            invoice_id="INV-0002",
            order_id="ORD-0002",
            amount=o2_cost,
            amount_paid=500.0,
            payment_mode="Card",
            payment_status="Partial",
            invoice_date=o2_date + timedelta(minutes=15),
        )
    )

    # ORD-0003 (PAT-0003 / patient3): Results Entered (today) - Pending approval & Unpaid invoice
    o3_tests = ["TST-0011", "TST-0012", "TST-0017"]
    o3_cost = sum(tests[t].price for t in o3_tests)
    o3_date = now - timedelta(hours=3)
    db.add(
        OrderMaster(
            order_id="ORD-0003",
            patient_id="PAT-0003",
            doctor_id="DOC-0003",
            order_date=o3_date,
            total_cost=o3_cost,
            status="Results Entered",
        )
    )
    for tid in o3_tests:
        db.add(OrderItems(order_id="ORD-0003", test_id=tid))
    db.add(
        SampleMaster(
            sample_id="SMP-0003",
            order_id="ORD-0003",
            sample_type="Blood",
            collection_time=o3_date + timedelta(minutes=20),
            status="Processing",
        )
    )
    db.add_all(
        [
            ResultMaster(
                result_id="RES-0006",
                sample_id="SMP-0003",
                order_id="ORD-0003",
                test_id="TST-0011",
                result_value=1.1,
                flag="Normal",
                approval_status="Pending",
            ),
            ResultMaster(
                result_id="RES-0007",
                sample_id="SMP-0003",
                order_id="ORD-0003",
                test_id="TST-0012",
                result_value=24.5,
                flag="High",
                approval_status="Pending",
            ),
            ResultMaster(
                result_id="RES-0008",
                sample_id="SMP-0003",
                order_id="ORD-0003",
                test_id="TST-0017",
                result_value=21.0,
                flag="Low",
                approval_status="Pending",
            ),
        ]
    )
    db.add(
        BillingMaster(
            invoice_id="INV-0003",
            order_id="ORD-0003",
            amount=o3_cost,
            amount_paid=0.0,
            payment_mode=None,
            payment_status="Unpaid",
            invoice_date=o3_date,
        )
    )

    # ORD-0004: Sample Collected (today) - Unpaid invoice
    o4_tests = ["TST-0001", "TST-0002", "TST-0013"]
    o4_cost = sum(tests[t].price for t in o4_tests)
    o4_date = now - timedelta(hours=2)
    db.add(
        OrderMaster(
            order_id="ORD-0004",
            patient_id="PAT-0004",
            doctor_id="DOC-0001",
            order_date=o4_date,
            total_cost=o4_cost,
            status="Sample Collected",
        )
    )
    for tid in o4_tests:
        db.add(OrderItems(order_id="ORD-0004", test_id=tid))
    db.add(
        SampleMaster(
            sample_id="SMP-0004",
            order_id="ORD-0004",
            sample_type="Blood",
            collection_time=o4_date + timedelta(minutes=15),
            status="Collected",
        )
    )
    db.add(
        BillingMaster(
            invoice_id="INV-0004",
            order_id="ORD-0004",
            amount=o4_cost,
            amount_paid=0.0,
            payment_mode=None,
            payment_status="Unpaid",
            invoice_date=o4_date,
        )
    )

    # ORD-0005: Ordered (today) - Unpaid invoice
    o5_tests = ["TST-0004", "TST-0016"]
    o5_cost = sum(tests[t].price for t in o5_tests)
    o5_date = now - timedelta(minutes=30)
    db.add(
        OrderMaster(
            order_id="ORD-0005",
            patient_id="PAT-0005",
            doctor_id=None,
            order_date=o5_date,
            total_cost=o5_cost,
            status="Ordered",
        )
    )
    for tid in o5_tests:
        db.add(OrderItems(order_id="ORD-0005", test_id=tid))
    db.add(
        BillingMaster(
            invoice_id="INV-0005",
            order_id="ORD-0005",
            amount=o5_cost,
            amount_paid=0.0,
            payment_mode=None,
            payment_status="Unpaid",
            invoice_date=o5_date,
        )
    )

    db.commit()
