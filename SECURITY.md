# Security Policy

## Project Status

GFI Dental OS is an engineering foundation and portfolio reference repository using synthetic sample data only. It is not a certified clinical, HIPAA, or DPDP production deployment. Do not submit real patient data (PHI), clinic credentials, or live production secrets in issues, pull requests, or test reports.

## Supported Versions

Security fixes are applied only to the latest commit on `main`.

## Reporting a Vulnerability

Please report suspected security issues privately by emailing **supportgfidental@gmail.com** (or using GitHub Private Vulnerability Reporting if enabled on this repository).

Please avoid opening public GitHub issues for:
- Authentication, JWT, or authorization bypasses
- Multi-tenant / Row Level Security (RLS) isolation issues
- Prompt injection, RAG cross-tenant leakage, or egress-gate bypasses
- Exposed credentials or sensitive configuration

Include the affected file or endpoint, reproduction steps using synthetic data, and potential impact. Reports are reviewed on a best-effort basis, aiming to acknowledge within 72 hours.
