# FHIR API Reference — Healthcare RAG Policy Navigator

## Overview

FHIR (Fast Healthcare Interoperability Resources) R4 is used to fetch **live patient data at query time only**.
Patient records are **never embedded or stored in the vector database (FAISS)**.
All FHIR data is de-identified via the PHI masking layer (Microsoft Presidio) before any external API call.

---

## Server Endpoints

| Environment | Base URL |
|-------------|----------|
| Development | `https://hapi.fhir.org/baseR4` |
| Production   | Configured via `FHIR_BASE_URL` environment variable |

---

## Resources Fetched Per Query

| FHIR Resource | Endpoint | Fields Used | Purpose |
|--------------|----------|-------------|---------|
| `Patient` | `/Patient/{id}` | `name`, `birthDate`, `gender` | Patient demographics (masked before use) |
| `Coverage` | `/Coverage?patient={id}` | `type`, `payor`, `subscriberId`, `period` | Insurance plan type and status |
| `Condition` | `/Condition?patient={id}&clinical-status=active` | `code.text`, `clinicalStatus` | Active diagnoses |
| `MedicationRequest` | `/MedicationRequest?patient={id}&status=active` | `medicationCodeableConcept.text`, `dosageInstruction` | Current medications |
| `ExplanationOfBenefit` | `/ExplanationOfBenefit?patient={id}&_count=5` | `item[].productOrService`, `payment` | Recent claims (used to infer coverage patterns) |

---

## PHI Fields and Masking Strategy

| FHIR Field | Raw Value Example | Masked Output |
|-----------|------------------|--------------|
| `Patient.name` | "John Michael Doe" | `[PATIENT]` |
| `Patient.birthDate` | "1952-04-10" | `[AGE: 73]` (computed from DOB) |
| `Patient.gender` | "male" | "Male" (kept — not PHI) |
| `Coverage.subscriberId` | "1EG4-TE5-MK72" | `[MEMBER: a3f2...]` (SHA-256 prefix) |
| `Coverage.type` | "Medicare Part B" | "Medicare Part B" (kept — not PHI) |
| `Condition.code.text` | "Diabetes mellitus type 2" | "Diabetes mellitus type 2" (kept — clinically needed) |
| `MedicationRequest.text` | "Metformin 500 MG" | "Metformin 500 MG" (kept — clinically needed) |

---

## Normalized Patient Summary (Output of Masking Layer)

This is what is passed into the RAG prompt — a plain-text summary with no raw PHI:

```
Patient: [PATIENT], Age: 73, Gender: Male
Insurance: Medicare Part A & B | Member: [MEMBER: a3f2] | Status: Active
Active Conditions: Diabetes mellitus type 2, Hypertension (essential)
Current Medications: Metformin 500 MG, Lisinopril 10 MG
Recent Claims: Outpatient physician visit, Laboratory test (metabolic panel)
```

---

## Sample API Call

```python
import requests

FHIR_BASE = "https://hapi.fhir.org/baseR4"

def fetch_patient(patient_id: str) -> dict:
    """Fetch patient resource from FHIR server."""
    response = requests.get(
        f"{FHIR_BASE}/Patient/{patient_id}",
        headers={"Accept": "application/fhir+json"},
        timeout=10
    )
    response.raise_for_status()
    return response.json()
```

---

## Edge Cases & Fallback Behavior

| Scenario | Behavior |
|---------|---------|
| Patient ID not provided | Skip FHIR fetch; answer using policy only |
| FHIR server returns 404 | Log warning; answer using policy only |
| FHIR server timeout (>10s) | Retry once; if still fails, proceed without patient context |
| Missing `Coverage` resource | Omit insurance field from summary; note "Insurance data unavailable" |
| Missing `Condition` resources | Omit conditions field |
| Multiple active `Coverage` records | List all plans in summary |
| `ExplanationOfBenefit` empty | Omit recent claims field |
| Malformed JSON from FHIR | Catch `JSONDecodeError`; proceed without patient context |

---

## Environment Variables Required

```env
FHIR_BASE_URL=https://hapi.fhir.org/baseR4
FHIR_TIMEOUT_SECONDS=10
FHIR_RETRY_COUNT=1
```

---

## References

- FHIR R4 Specification: https://hl7.org/fhir/R4/
- HAPI FHIR Test Server: https://hapi.fhir.org/
- SMART on FHIR Auth (Production): https://docs.smarthealthit.org/
- Microsoft Presidio (PHI Masking): https://microsoft.github.io/presidio/
