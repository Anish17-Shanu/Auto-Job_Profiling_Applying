import re
from dataclasses import dataclass

DISPLAY_NAMES = {
    "aws": "AWS",
    "gcp": "GCP",
    "sql": "SQL",
    "nosql": "NoSQL",
    "api": "API",
    "rest api": "REST API",
    "graphql": "GraphQL",
    "grpc": "gRPC",
    "html": "HTML",
    "css": "CSS",
    "sass": "Sass",
    "seo": "SEO",
    "sem": "SEM",
    "ux": "UX",
    "ui": "UI",
    "ux design": "UX Design",
    "ui design": "UI Design",
    "c++": "C++",
    "c#": "C#",
    ".net": ".NET",
    "node.js": "Node.js",
    "vue.js": "Vue.js",
    "next.js": "Next.js",
    "express.js": "Express.js",
    "ci/cd": "CI/CD",
    "etl": "ETL",
    "nlp": "NLP",
    "mlops": "MLOps",
    "crm": "CRM",
    "erp": "ERP",
    "hr": "HR",
    "qa": "QA",
    "soc": "SOC",
    "siem": "SIEM",
    "hipaa": "HIPAA",
    "gdpr": "GDPR",
    "soc 2": "SOC 2",
    "iso 27001": "ISO 27001",
    "nist": "NIST",
    "itil": "ITIL",
    "tcp/ip": "TCP/IP",
    "dns": "DNS",
    "plc": "PLC",
    "cad": "CAD",
    "hvac": "HVAC",
    "cdl": "CDL",
    "pmp": "PMP",
    "cpa": "CPA",
    "six sigma": "Six Sigma",
    "power bi": "Power BI",
    "google analytics": "Google Analytics",
    "google ads": "Google Ads",
    "facebook ads": "Facebook Ads",
    "a/b testing": "A/B Testing",
    "github actions": "GitHub Actions",
    "gitlab ci": "GitLab CI",
    "spring boot": "Spring Boot",
    "ruby on rails": "Ruby on Rails",
    "react native": "React Native",
    "adobe xd": "Adobe XD",
    "jira": "Jira",
    "sap": "SAP",
    "sas": "SAS",
}

# canonical skill -> aliases. Aliases are matched on word boundaries.
SKILL_ALIASES: dict[str, list[str]] = {
    "Python": ["python"],
    "Java": ["java"],
    "JavaScript": ["javascript", "ecmascript"],
    "TypeScript": ["typescript"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "csharp"],
    ".NET": [".net", "asp.net", "dotnet"],
    "Go": ["golang", "go language", "go developer", "go engineer", "go programming"],
    "Rust": ["rust"],
    "Ruby": ["ruby"],
    "PHP": ["php"],
    "Swift": ["swift"],
    "Kotlin": ["kotlin"],
    "Scala": ["scala"],
    "R": ["r programming", "r language", "rstudio", "tidyverse"],
    "MATLAB": ["matlab"],
    "Perl": ["perl"],
    "Elixir": ["elixir"],
    "Dart": ["dart"],
    "SQL": ["sql"],
    "NoSQL": ["nosql", "mongo", "mongodb", "cassandra", "dynamodb", "couchdb"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql", "mariadb"],
    "SQLite": ["sqlite"],
    "Oracle": ["oracle database", "oracle db", "pl/sql"],
    "Snowflake": ["snowflake"],
    "BigQuery": ["bigquery", "big query"],
    "Redshift": ["redshift"],
    "Databricks": ["databricks"],
    "Spark": ["apache spark", "pyspark", "spark"],
    "Hadoop": ["hadoop", "hdfs", "mapreduce"],
    "Kafka": ["kafka"],
    "Airflow": ["airflow"],
    "dbt": ["dbt", "data build tool"],
    "ETL": ["etl", "elt", "data pipelines", "data pipeline"],
    "Data Warehousing": ["data warehouse", "data warehousing", "dimensional modeling"],
    "Data Modeling": ["data modeling", "data modelling", "schema design"],
    "Data Analysis": ["data analysis", "data analytics", "analytics"],
    "Data Science": ["data science", "data scientist"],
    "Machine Learning": ["machine learning", "ml models", "predictive modeling", "predictive modelling"],
    "Deep Learning": ["deep learning", "neural networks"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "image recognition"],
    "Statistics": ["statistics", "statistical analysis", "statistical modeling"],
    "A/B Testing": ["a/b testing", "ab testing", "split testing"],
    "Experimentation": ["experimentation", "experiment design", "experiment analysis"],
    "Tableau": ["tableau"],
    "Power BI": ["power bi", "powerbi"],
    "Looker": ["looker", "looker studio"],
    "Excel": ["excel", "microsoft excel", "spreadsheets"],
    "Google Analytics": ["google analytics", "ga4"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Scikit-learn": ["scikit-learn", "sklearn"],
    "TensorFlow": ["tensorflow"],
    "PyTorch": ["pytorch"],
    "MLOps": ["mlops", "model deployment", "model monitoring"],
    "Docker": ["docker", "containers"],
    "Kubernetes": ["kubernetes", "k8s", "eks", "gke", "aks"],
    "Terraform": ["terraform"],
    "Ansible": ["ansible"],
    "AWS": ["aws", "amazon web services", "ec2", "s3", "lambda"],
    "Azure": ["azure", "microsoft azure"],
    "GCP": ["gcp", "google cloud", "google cloud platform"],
    "CI/CD": ["ci/cd", "continuous integration", "continuous delivery", "continuous deployment"],
    "Jenkins": ["jenkins"],
    "GitHub Actions": ["github actions"],
    "GitLab CI": ["gitlab ci", "gitlab pipelines"],
    "Git": ["git", "version control"],
    "Linux": ["linux", "ubuntu", "debian", "centos", "rhel"],
    "Bash": ["bash", "shell scripting", "shell scripts"],
    "REST API": ["rest api", "restful api", "restful services", "rest apis"],
    "GraphQL": ["graphql"],
    "Microservices": ["microservices", "microservice architecture"],
    "gRPC": ["grpc"],
    "WebSockets": ["websockets", "websocket"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "Sass": ["sass", "scss"],
    "React": ["react", "react.js", "reactjs"],
    "Vue.js": ["vue", "vue.js", "vuejs"],
    "Angular": ["angular", "angularjs"],
    "Next.js": ["next.js", "nextjs"],
    "Node.js": ["node.js", "nodejs", "node js"],
    "Express.js": ["express.js", "expressjs"],
    "Django": ["django"],
    "Flask": ["flask"],
    "FastAPI": ["fastapi"],
    "Spring Boot": ["spring boot", "springboot", "spring framework"],
    "Ruby on Rails": ["ruby on rails", "rails"],
    "Laravel": ["laravel"],
    "React Native": ["react native"],
    "Flutter": ["flutter"],
    "Android": ["android", "android sdk"],
    "iOS": ["ios", "ios development"],
    "SwiftUI": ["swiftui"],
    "Jetpack Compose": ["jetpack compose"],
    "Unity": ["unity", "unity3d"],
    "WordPress": ["wordpress"],
    "Shopify": ["shopify"],
    "Magento": ["magento"],
    "Salesforce": ["salesforce"],
    "SAP": ["sap"],
    "ServiceNow": ["servicenow"],
    "Workday": ["workday"],
    "HubSpot": ["hubspot"],
    "Jira": ["jira"],
    "Confluence": ["confluence"],
    "Figma": ["figma"],
    "Sketch": ["sketch"],
    "Adobe XD": ["adobe xd"],
    "Photoshop": ["photoshop", "adobe photoshop"],
    "Illustrator": ["illustrator", "adobe illustrator"],
    "InDesign": ["indesign", "adobe indesign"],
    "UX Design": ["ux design", "user experience design", "user experience"],
    "UI Design": ["ui design", "user interface design", "user interface"],
    "User Research": ["user research", "usability testing", "customer research"],
    "Prototyping": ["prototyping", "wireframing", "wireframes"],
    "Design Systems": ["design systems", "design system", "component library"],
    "Accessibility": ["accessibility", "wcag", "a11y", "section 508"],
    "SEO": ["seo", "search engine optimization"],
    "SEM": ["sem", "search engine marketing"],
    "Content Marketing": ["content marketing", "content strategy"],
    "Copywriting": ["copywriting", "copywriter"],
    "Email Marketing": ["email marketing", "email campaigns"],
    "Social Media Marketing": ["social media marketing", "social media"],
    "Google Ads": ["google ads", "adwords", "google adwords"],
    "Facebook Ads": ["facebook ads", "meta ads"],
    "Marketing Automation": ["marketing automation", "marketo", "pardot"],
    "CRM": ["crm", "customer relationship management"],
    "Sales": ["sales", "sales cycle", "quota"],
    "Business Development": ["business development", "bizdev"],
    "Account Management": ["account management", "client management"],
    "Customer Success": ["customer success"],
    "Customer Support": ["customer support", "customer service", "help desk"],
    "Negotiation": ["negotiation", "negotiating"],
    "Product Management": ["product management", "product manager"],
    "Product Strategy": ["product strategy", "product vision"],
    "Roadmapping": ["roadmap", "roadmapping", "product roadmap"],
    "Agile": ["agile", "agile methodologies"],
    "Scrum": ["scrum"],
    "Kanban": ["kanban"],
    "Project Management": ["project management", "program management"],
    "Stakeholder Management": ["stakeholder management", "stakeholders"],
    "Business Analysis": ["business analysis", "business analyst"],
    "Requirements Gathering": ["requirements gathering", "requirements analysis", "business requirements"],
    "Process Improvement": ["process improvement", "process optimization", "process optimisation"],
    "Lean": ["lean", "lean methodology"],
    "Six Sigma": ["six sigma", "dmaic"],
    "Operations Management": ["operations management", "business operations"],
    "Supply Chain": ["supply chain", "supply chain management"],
    "Logistics": ["logistics"],
    "Inventory Management": ["inventory management", "inventory control"],
    "Procurement": ["procurement", "purchasing"],
    "Quality Assurance": ["quality assurance", "qa", "test automation", "automated testing", "selenium", "pytest", "cypress", "playwright"],
    "Quality Control": ["quality control", "qc"],
    "Risk Management": ["risk management", "risk assessment"],
    "Compliance": ["compliance", "regulatory compliance"],
    "Auditing": ["auditing", "internal audit", "audit"],
    "Accounting": ["accounting", "gaap", "ifrs"],
    "Bookkeeping": ["bookkeeping", "accounts payable", "accounts receivable"],
    "Financial Analysis": ["financial analysis", "financial analyst"],
    "Financial Modeling": ["financial modeling", "financial modelling", "dcf"],
    "Budgeting": ["budgeting", "budget management"],
    "Forecasting": ["forecasting", "forecast"],
    "Valuation": ["valuation", "company valuation"],
    "Investment Analysis": ["investment analysis", "investment research"],
    "Portfolio Management": ["portfolio management"],
    "Insurance": ["insurance", "policy administration"],
    "Underwriting": ["underwriting", "underwriter"],
    "Claims Processing": ["claims processing", "claims management"],
    "Tax Preparation": ["tax preparation", "tax filing", "taxation"],
    "Payroll": ["payroll", "payroll processing"],
    "Human Resources": ["human resources", "hr"],
    "Recruiting": ["recruiting", "recruitment", "talent acquisition"],
    "Talent Acquisition": ["talent acquisition", "sourcing candidates", "candidate sourcing"],
    "Employee Relations": ["employee relations", "employee engagement"],
    "Compensation": ["compensation", "compensation planning", "total rewards"],
    "Benefits": ["benefits administration", "employee benefits"],
    "Learning and Development": ["learning and development", "training programs", "instructional design"],
    "Organizational Development": ["organizational development", "organisational development"],
    "Change Management": ["change management"],
    "Public Speaking": ["public speaking", "public speaker"],
    "Technical Writing": ["technical writing", "technical writer", "documentation"],
    "Grant Writing": ["grant writing", "grant proposals"],
    "Editing": ["editing", "copy editing", "proofreading"],
    "Translation": ["translation", "translation services", "localization", "localisation"],
    "Spanish": ["spanish"],
    "French": ["french"],
    "German": ["german"],
    "Mandarin": ["mandarin", "chinese"],
    "Arabic": ["arabic"],
    "Hindi": ["hindi"],
    "Portuguese": ["portuguese"],
    "Leadership": ["leadership", "team leadership"],
    "Team Management": ["team management", "people management", "manage a team"],
    "Mentoring": ["mentoring", "mentorship"],
    "Coaching": ["coaching"],
    "Conflict Resolution": ["conflict resolution", "de-escalation"],
    "Time Management": ["time management", "prioritization", "prioritisation"],
    "Critical Thinking": ["critical thinking"],
    "Problem Solving": ["problem solving", "problem-solving"],
    "Communication": ["communication", "written communication", "verbal communication"],
    "Collaboration": ["collaboration", "cross-functional"],
    "Presentation Skills": ["presentation skills", "presentations"],
    "Data Visualization": ["data visualization", "data visualisation", "dashboards", "dashboarding"],
    "Reporting": ["reporting", "reports"],
    "Documentation": ["documentation", "process documentation"],
    "Training": ["training", "trainer"],
    "Healthcare": ["healthcare", "health care", "clinical care"],
    "Nursing": ["nursing", "registered nurse", "rn"],
    "Patient Care": ["patient care", "patient support"],
    "Clinical Research": ["clinical research", "clinical trials"],
    "HIPAA": ["hipaa"],
    "Medical Coding": ["medical coding", "icd-10", "cpt coding"],
    "Pharmacy": ["pharmacy", "pharmacist"],
    "Physical Therapy": ["physical therapy", "physiotherapy"],
    "Teaching": ["teaching", "teacher", "instructor"],
    "Curriculum Development": ["curriculum development", "lesson planning"],
    "Classroom Management": ["classroom management"],
    "Legal Research": ["legal research"],
    "Contract Law": ["contract law", "contracts", "contract review"],
    "Litigation": ["litigation"],
    "Paralegal": ["paralegal"],
    "Intellectual Property": ["intellectual property", "patents", "trademarks"],
    "Cybersecurity": ["cybersecurity", "cyber security", "information security"],
    "Penetration Testing": ["penetration testing", "pen testing", "ethical hacking"],
    "Incident Response": ["incident response", "security incidents"],
    "SIEM": ["siem", "splunk", "sentinel"],
    "SOC": ["soc", "security operations center", "security operations centre"],
    "Network Security": ["network security", "firewall"],
    "Firewalls": ["firewall", "palo alto", "fortinet"],
    "Identity and Access Management": ["identity and access management", "iam", "okta", "active directory"],
    "Cryptography": ["cryptography", "encryption"],
    "Vulnerability Management": ["vulnerability management", "vulnerability scanning"],
    "Cloud Security": ["cloud security"],
    "Compliance Frameworks": ["compliance frameworks", "control frameworks"],
    "ISO 27001": ["iso 27001", "iso27001"],
    "SOC 2": ["soc 2", "soc2", "soc 2 type ii"],
    "GDPR": ["gdpr"],
    "NIST": ["nist", "nist csf"],
    "ITIL": ["itil"],
    "Technical Support": ["technical support", "it support", "desktop support"],
    "System Administration": ["system administration", "sysadmin", "systems administrator"],
    "Networking": ["networking", "tcp/ip", "dns", "dhcp", "vpn"],
    "TCP/IP": ["tcp/ip"],
    "DNS": ["dns"],
    "VMware": ["vmware", "vsphere", "esxi"],
    "Virtualization": ["virtualization", "virtualisation", "hypervisor"],
    "Windows Server": ["windows server"],
    "Active Directory": ["active directory", "azure ad", "entra id"],
    "PowerShell": ["powershell"],
    "Embedded Systems": ["embedded systems", "firmware", "microcontrollers"],
    "PLC": ["plc", "programmable logic controller"],
    "CAD": ["cad", "computer-aided design"],
    "AutoCAD": ["autocad"],
    "SolidWorks": ["solidworks"],
    "Mechanical Engineering": ["mechanical engineering"],
    "Electrical Engineering": ["electrical engineering"],
    "Civil Engineering": ["civil engineering"],
    "Manufacturing": ["manufacturing", "production line"],
    "Construction": ["construction", "construction management"],
    "Welding": ["welding", "welder"],
    "HVAC": ["hvac", "heating ventilation air conditioning"],
    "Forklift Operation": ["forklift", "forklift operation"],
    "CDL": ["cdl", "commercial driver's license", "commercial drivers license"],
    "Food Safety": ["food safety", "haccp", "servsafe"],
    "Hospitality": ["hospitality", "hotel management"],
    "Event Planning": ["event planning", "event management"],
    "Retail": ["retail", "retail sales"],
    "Merchandising": ["merchandising", "visual merchandising"],
    "Cold Calling": ["cold calling", "cold outreach"],
    "Lead Generation": ["lead generation", "prospecting"],
    "Proposal Writing": ["proposal writing", "rfp", "request for proposal"],
    "Contract Negotiation": ["contract negotiation", "contract negotiations"],
    "PMP": ["pmp", "project management professional"],
    "CPA": ["cpa", "certified public accountant"],
    "SAS": ["sas programming", "sas software"],
    "Google Workspace": ["google workspace", "g suite", "gsuite"],
    "Microsoft Office": ["microsoft office", "office 365", "microsoft 365"],
}


def _compile(alias: str) -> re.Pattern[str]:
    escaped = re.escape(alias.lower())
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", re.IGNORECASE)


COMPILED_ALIASES: list[tuple[str, re.Pattern[str]]] = [
    (canonical, _compile(alias))
    for canonical, aliases in SKILL_ALIASES.items()
    for alias in aliases
]


def display_name(canonical: str) -> str:
    return DISPLAY_NAMES.get(canonical.lower(), canonical)


def canonicalize_skill(raw: str) -> str | None:
    value = raw.strip()
    if not value:
        return None
    normalized = value.lower()
    for canonical, aliases in SKILL_ALIASES.items():
        if normalized == canonical.lower() or normalized in (alias.lower() for alias in aliases):
            return display_name(canonical)
    matched = detect_skills_in_text(value)
    if matched:
        return sorted(matched, key=len, reverse=True)[0]
    return value[:80]


def detect_skills_in_text(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for canonical, pattern in COMPILED_ALIASES:
        if pattern.search(text):
            name = display_name(canonical)
            if name not in found:
                found.append(name)
    return found


@dataclass
class ExtractedSkills:
    required: list[str]
    preferred: list[str]


REQUIRED_HEADINGS = (
    "requirements",
    "required",
    "qualifications",
    "must have",
    "must-have",
    "what you'll need",
    "what you need",
    "who you are",
    "minimum qualifications",
    "basic qualifications",
    "skills and experience",
    "experience required",
    "you have",
)
PREFERRED_HEADINGS = (
    "preferred",
    "nice to have",
    "nice-to-have",
    "bonus",
    "plus",
    "desired",
    "preferred qualifications",
    "additional qualifications",
    "good to have",
    "stand out",
)
NEUTRAL_HEADINGS = (
    "responsibilities",
    "what you'll do",
    "about the role",
    "the role",
    "job description",
    "overview",
    "about you",
    "day to day",
)


def _heading_bucket(line: str) -> str | None:
    stripped = line.strip().strip(":").lower()
    if not stripped or len(stripped) > 80:
        return None
    if any(stripped.startswith(heading) or heading in stripped for heading in REQUIRED_HEADINGS):
        return "required"
    if any(stripped.startswith(heading) or heading in stripped for heading in PREFERRED_HEADINGS):
        return "preferred"
    if any(stripped.startswith(heading) or heading in stripped for heading in NEUTRAL_HEADINGS):
        return "neutral"
    return None


def extract_job_skills(description: str, title: str = "") -> ExtractedSkills:
    required: set[str] = set(detect_skills_in_text(title))
    preferred: set[str] = set()
    neutral: set[str] = set()
    bucket = "neutral"
    saw_heading = False

    for raw_line in (description or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        new_bucket = _heading_bucket(line)
        if new_bucket:
            bucket = new_bucket
            saw_heading = True
            rest = re.sub(r"^[^:]{0,60}:\s*", "", line)
            if rest and rest != line:
                line = rest
            else:
                continue
        detected = set(detect_skills_in_text(line))
        if not detected:
            continue
        if bucket == "required":
            required |= detected
        elif bucket == "preferred":
            preferred |= detected
        else:
            neutral |= detected

    if not saw_heading:
        required |= neutral
        neutral = set()
    else:
        if not required:
            required |= neutral
            neutral = set()
        else:
            preferred |= neutral - required

    preferred -= required
    return ExtractedSkills(required=sorted(required), preferred=sorted(preferred))


def normalize_candidate_skills(raw_skills: list[str]) -> list[str]:
    result: list[str] = []
    for raw in raw_skills:
        canonical = canonicalize_skill(raw)
        if canonical and canonical not in result:
            result.append(canonical)
    return result
