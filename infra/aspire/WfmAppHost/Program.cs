// Local development orchestration for Gijima WFM (tech spec section 9).
// Aspire only starts and wires the services; no production code depends on it.
// CI and hosted environments run the same container images without Aspire.

var builder = DistributedApplication.CreateBuilder(args);

const string apiDir = "../../../api";
const string webDir = "../../../web";

// pgAdmin 4 (open source, PostgreSQL licence) is a development-only data browser. Aspire connects
// it to the database automatically, so there is nothing to type in; the fixed port keeps the URL
// the same between runs.
var postgres = builder
    .AddPostgres("postgres")
    .WithDataVolume("wfm-pgdata")
    .WithPgAdmin(pgAdmin => pgAdmin.WithHostPort(5050));
var db = postgres.AddDatabase("wfm");
var valkey = builder.AddValkey("valkey");

// Password for the synthetic demo accounts: generated once and kept in user secrets, so no
// password is ever written into the repository.
var demoPassword = builder.AddParameter(
    "demo-password",
    new GenerateParameterDefault { MinLength = 16, Special = false },
    secret: true,
    persist: true);

// A real LDAP directory for development, so directory sign-in is exercised end to end. It holds
// synthetic people only (see `manage.py seed_demo_directory`). The admin password is generated
// and kept in user secrets like the demo password.
var ldapAdminPassword = builder.AddParameter(
    "ldap-admin-password",
    new GenerateParameterDefault { MinLength = 16, Special = false },
    secret: true,
    persist: true);

var ldap = builder.AddContainer("openldap", "osixia/openldap", "1.5.0")
    .WithEnvironment("LDAP_ORGANISATION", "Example")
    .WithEnvironment("LDAP_DOMAIN", "example.org")
    .WithEnvironment("LDAP_ADMIN_PASSWORD", ldapAdminPassword)
    .WithEnvironment("LDAP_TLS", "false")
    .WithEndpoint(port: 3890, targetPort: 389, name: "ldap", isProxied: false);

// Identity providers offered on the login page (requirement AUTH-01..03). No secret appears
// here: the directory provider names the environment variable that holds its bind password.
const string identityProviders = """
[
  {
    "kind": "ldap",
    "key": "corp",
    "label": "Company directory",
    "server_uri": "ldap://localhost:3890",
    "allow_insecure": true,
    "bind_dn": "cn=admin,dc=example,dc=org",
    "bind_password_env": "LDAP_BIND_PASSWORD",
    "user_search_base": "ou=people,dc=example,dc=org",
    "user_filter": "(uid={username})",
    "subject_attribute": "entryUUID",
    "username_attribute": "uid",
    "group_base": "ou=groups,dc=example,dc=org",
    "group_format": "cn",
    "groups_from_member_of": false,
    "provisioning": {
      "mode": "auto",
      "trust_attributes": true,
      "role_rules": [
        { "group": "WFM Admins", "role": "admin" },
        { "group": "WFM Planners", "role": "planner" },
        { "group": "WFM Leads", "role": "lead" },
        { "group": "WFM Agents", "role": "agent" }
      ]
    }
  }
]
""";

// One-off: apply database migrations before anything else starts.
var migrate = builder.AddPythonApp("migrate", apiDir, "manage.py")
    .WithUv()
    .WithArgs("migrate", "--noinput")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WaitFor(db);

// One-off: create the synthetic demo logins (development settings only; the command refuses to
// run elsewhere). It is idempotent, so it is safe on every start.
var seed = builder.AddPythonApp("seed-demo", apiDir, "manage.py")
    .WithUv()
    .WithArgs("seed_demo", "--reset-passwords")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WithEnvironment("WFM_DEMO_PASSWORD", demoPassword)
    .WaitForCompletion(migrate);

// One-off: put the synthetic people and groups into the directory (waits for it to start).
var seedDirectory = builder.AddPythonApp("seed-directory", apiDir, "manage.py")
    .WithUv()
    .WithArgs("seed_demo_directory")
    .WithEnvironment("LDAP_URI", "ldap://localhost:3890")
    .WithEnvironment("LDAP_ADMIN_PASSWORD", ldapAdminPassword)
    .WithEnvironment("WFM_DEMO_PASSWORD", demoPassword)
    .WaitFor(ldap);

// On demand (press Start in the dashboard): delete the synthetic data the browser tests import
// into the "E2E Queue". Never touches another queue; the command refuses outside development.
builder.AddPythonApp("purge-e2e-data", apiDir, "manage.py")
    .WithUv()
    .WithArgs("purge_e2e_data")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WaitForCompletion(migrate)
    .WithExplicitStart();

// On demand (press Start in the dashboard): fill the database with an invented, believable
// contact centre (history, staff, forecasts, rosters, leave, tickets) for demonstrations. It
// refuses outside development. Pressed again later, it brings the demo up to today (adds only).
builder.AddPythonApp("seed-demo-data", apiDir, "manage.py")
    .WithUv()
    .WithArgs("seed_demo_data")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WaitForCompletion(seed)
    .WithExplicitStart();

// Optional operations dashboards (requirement OBS-11, ADR 0004): `just dev-grafana` sets WFM_GRAFANA=1.
// The API and worker then send a second copy of their (already scrubbed) spans to an OpenTelemetry
// Collector, which feeds Jaeger (traces) and Prometheus (request metrics derived from the spans);
// Grafana shows them. Off by default: nothing here starts, and nothing changes, without the flag.
// Grafana is AGPL-3.0 and runs as a separate, unmodified service. Development only: it is anonymous
// and bound to this machine, like the Aspire dashboard.
var withGrafana = builder.Configuration["WFM_GRAFANA"] == "1";
string? otlpMirror = null;
if (withGrafana)
{
    string Observability(params string[] parts) =>
        Path.GetFullPath(Path.Combine([builder.AppHostDirectory, "..", "..", "observability", .. parts]));

    var jaeger = builder.AddContainer("jaeger", "jaegertracing/jaeger", "2.5.0")
        .WithHttpEndpoint(port: 16686, targetPort: 16686, name: "ui", isProxied: false)
        .WithEndpoint(targetPort: 4317, name: "otlp-grpc", scheme: "http");

    var collector = builder.AddContainer("otel-collector", "otel/opentelemetry-collector-contrib", "0.128.0")
        .WithBindMount(Observability("otel-collector.yaml"), "/etc/otelcol-contrib/config.yaml", isReadOnly: true)
        .WithHttpEndpoint(port: 4318, targetPort: 4318, name: "otlp-http", isProxied: false)
        .WithEndpoint(targetPort: 8889, name: "metrics", scheme: "http")
        .WaitFor(jaeger);

    var prometheus = builder.AddContainer("prometheus", "prom/prometheus", "v3.4.0")
        .WithBindMount(Observability("prometheus.yml"), "/etc/prometheus/prometheus.yml", isReadOnly: true)
        .WithHttpEndpoint(port: 9090, targetPort: 9090, name: "ui", isProxied: false)
        .WaitFor(collector);

    builder.AddContainer("grafana", "grafana/grafana-oss", "12.0.2")
        .WithBindMount(Observability("grafana", "provisioning"), "/etc/grafana/provisioning", isReadOnly: true)
        .WithBindMount(Observability("grafana", "dashboards"), "/var/lib/grafana/dashboards", isReadOnly: true)
        .WithEnvironment("GF_AUTH_ANONYMOUS_ENABLED", "true")
        .WithEnvironment("GF_AUTH_ANONYMOUS_ORG_ROLE", "Admin")
        .WithEnvironment("GF_AUTH_DISABLE_LOGIN_FORM", "true")
        .WithEnvironment("GF_ANALYTICS_REPORTING_ENABLED", "false")
        .WithEnvironment("GF_ANALYTICS_CHECK_FOR_UPDATES", "false")
        .WithEnvironment("GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH", "/var/lib/grafana/dashboards/api-health.json")
        .WithHttpEndpoint(port: 3000, targetPort: 3000, name: "ui", isProxied: false)
        .WaitFor(prometheus);

    // The API and worker run on the host, so they reach the collector through its published port.
    otlpMirror = "http://localhost:4318";
}

// Optional local model for the Copilot (ADR 0005): `just dev-model` sets WFM_LOCAL_MODEL=1.
// Ollama (MIT) runs in a container on this machine with the GPU, keeps the downloaded weights in a
// volume, and pulls the model on first start (several GB; later starts find it already there).
// The API is told where it is; without the flag nothing starts and the Copilot answers from its
// fixed rules alone. The port is published on localhost only, which the adapter requires.
var withLocalModel = builder.Configuration["WFM_LOCAL_MODEL"] == "1";
var copilotModel = builder.Configuration["WFM_COPILOT_MODEL"] ?? "qwen2.5:7b-instruct";
IResourceBuilder<ContainerResource>? ollama = null;
if (withLocalModel)
{
    ollama = builder.AddContainer("ollama", "ollama/ollama", "0.40.19")
        .WithVolume("wfm-ollama", "/root/.ollama")
        .WithContainerRuntimeArgs("--gpus=all")
        .WithEnvironment("OLLAMA_KEEP_ALIVE", "-1") // stay loaded: a cold load takes up to a minute
        .WithEntrypoint("/bin/sh")
        .WithArgs(
            "-c",
            $"ollama serve & until ollama list >/dev/null 2>&1; do sleep 1; done; ollama pull {copilotModel}; echo warm | ollama run {copilotModel} >/dev/null; wait")
        .WithHttpEndpoint(port: 11434, targetPort: 11434, name: "http", isProxied: false);
}

var api = builder.AddPythonApp("api", apiDir, "manage.py")
    .WithUv()
    .WithArgs("runserver", "127.0.0.1:8000", "--noreload")
    .WithHttpEndpoint(port: 8000, targetPort: 8000, name: "http", isProxied: false)
    .WithHttpHealthCheck("/readyz")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WithEnvironment("WFM_BROKER_URL", valkey.Resource.UriExpression)
    .WithEnvironment("WFM_IDENTITY_PROVIDERS", identityProviders)
    .WithEnvironment("LDAP_BIND_PASSWORD", ldapAdminPassword)
    // Gijima's white-label branding (BRAND-01..05). Other deployments set their own in .env;
    // with none set the app shows the neutral "Workforce Management" look.
    .WithEnvironment("WFM_BRAND_PRODUCT_NAME", "Gijima WFM")
    .WithEnvironment("WFM_BRAND_CUSTOMER_NAME", "Gijima")
    .WithEnvironment("WFM_BRAND_LOGO_URL", "/gijima-logo.png")
    .WithEnvironment("WFM_BRAND_LOGO_BADGE", "#000000")
    .WithEnvironment("WFM_BRAND_TAGLINE", "Technology people")
    .WithEnvironment("WFM_BRAND_FOOTER", "A proudly South African company focused on customer service.")
    .WithEnvironment("WFM_BRAND_COLOR", "#2a4fd0")
    .WithEnvironment("WFM_BRAND_COLOR_DARK", "#7b95ff")
    .WaitForCompletion(seed)
    .WaitForCompletion(seedDirectory)
    .WaitFor(valkey);
if (otlpMirror is not null) api.WithEnvironment("WFM_OTEL_MIRROR_ENDPOINT", otlpMirror);
if (ollama is not null)
{
    api.WithEnvironment("WFM_COPILOT_MODEL_URL", "http://127.0.0.1:11434")
        .WithEnvironment("WFM_COPILOT_MODEL", copilotModel)
        .WaitFor(ollama);
}

// Windows has no prefork pool, so the dev worker uses the solo pool.
var worker = builder.AddPythonExecutable("worker", apiDir, "celery")
    .WithUv()
    .WithArgs("-A", "config", "worker", "-l", "info", "-P", "solo")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WithEnvironment("WFM_BROKER_URL", valkey.Resource.UriExpression)
    .WaitForCompletion(migrate)
    .WaitFor(valkey);
if (otlpMirror is not null) worker.WithEnvironment("WFM_OTEL_MIRROR_ENDPOINT", otlpMirror);

// The Vue app. Vite proxies /api to the Django API so cookies stay same-origin.
// The scheduler: runs the nightly audit hash-chain check (CELERY_BEAT_SCHEDULE in settings).
builder.AddPythonExecutable("beat", apiDir, "celery")
    .WithUv()
    .WithArgs("-A", "config", "beat", "-l", "info")
    .WithEnvironment("DATABASE_URL", db.Resource.UriExpression)
    .WithEnvironment("WFM_BROKER_URL", valkey.Resource.UriExpression)
    .WaitForCompletion(migrate)
    .WaitFor(valkey);

// Browser spans go to /otlp on the web origin; Vite forwards them to the dashboard's OTLP/HTTP
// port, so telemetry stays inside our own infrastructure and needs no CORS.
var otlpHttp = builder.Configuration["ASPIRE_DASHBOARD_OTLP_HTTP_ENDPOINT_URL"]
    ?? "http://localhost:19889";

var web = builder.AddViteApp("web", webDir)
    .WithPnpm()
    .WithEnvironment("API_URL", api.GetEndpoint("http"))
    .WithEnvironment("OTLP_HTTP_URL", otlpHttp)
    .WithEnvironment("VITE_OTEL_ENABLED", "1")
    .WithEnvironment("VITE_DEMO_LOGINS", "1")
    .WithEnvironment("VITE_DEMO_PASSWORD", demoPassword)
    .WaitFor(api);
// With Grafana on, the dev server also copies browser spans to its collector (ADR 0004).
if (otlpMirror is not null) web.WithEnvironment("OTLP_MIRROR_URL", otlpMirror);

builder.Build().Run();
