# Databricks notebook source
# MAGIC %md
# MAGIC # POC Eneva - Governança de Acesso via API REST
# MAGIC **Objetivo:** Demonstrar que é possível gerenciar usuários e grupos no Databricks via REST API, simulando o fluxo que o SailPoint executará no cenário TO-BE.
# MAGIC
# MAGIC **Biblioteca utilizada:** `requests` — mesma lib que pode ser reutilizada no conector do SailPoint.
# MAGIC
# MAGIC ---

# COMMAND ----------

# MAGIC %md
# MAGIC ## Configuração Inicial
# MAGIC Defina o host do workspace e o token de autenticação.
# MAGIC
# MAGIC > **Nota:** No cenário TO-BE, o SailPoint utilizará um Service Principal com OAuth para autenticação. Nesta POC, utilizamos um Personal Access Token (PAT) para simplificar.

# COMMAND ----------

import requests
import json

# Configuração do workspace Databricks
DATABRICKS_HOST = dbutils.widgets.get("databricks_host") if "dbutils" in dir() else "https://<seu-workspace>.cloud.databricks.com"
DATABRICKS_TOKEN = dbutils.secrets.get(scope="poc-eneva", key="api-token") if "dbutils" in dir() else "<seu-token>"

# Headers padrão para todas as chamadas
HEADERS = {
    "Authorization": f"Bearer {DATABRICKS_TOKEN}",
    "Content-Type": "application/json"
}

# Configuração do grupo e usuários da POC
GRUPO_NOME = "analistas_ssma"
GRUPO_DISPLAY_NAME = "analistas_ssma"

# Stakeholders Eneva envolvidos no projeto
USUARIOS_ENEVA = [
    {"email": "andre@eneva.com.br", "nome": "Andre", "cargo": "Coordenador de Dados e IA"},
    {"email": "alessandro@eneva.com.br", "nome": "Alessandro", "cargo": "Governança de Dados"},
    {"email": "fred@eneva.com.br", "nome": "Fred", "cargo": "Gerente de Arquitetura Digital"},
    {"email": "andrea.medeiros@eneva.com.br", "nome": "Andrea Medeiros", "cargo": "Stakeholder"},
]

def print_response(descricao, response):
    """Helper para exibir resultado das chamadas API de forma padronizada."""
    print(f"{'='*60}")
    print(f"📌 {descricao}")
    print(f"   Status: {response.status_code}")
    try:
        print(f"   Response: {json.dumps(response.json(), indent=2)}")
    except:
        print(f"   Response: {response.text}")
    print(f"{'='*60}\n")

print("✅ Configuração carregada com sucesso.")
print(f"   Host: {DATABRICKS_HOST}")
print(f"   Grupo: {GRUPO_NOME}")
print(f"   Usuários: {len(USUARIOS_ENEVA)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 1 — Criar Grupo no Unity Catalog (SCIM API)
# MAGIC Cria o grupo `analistas_ssma` que representará o papel de analistas de SSMA no Unity Catalog.
# MAGIC
# MAGIC **Endpoint:** `POST /api/2.0/preview/scim/v2/Groups`
# MAGIC
# MAGIC > No cenário TO-BE, o SailPoint chamará este endpoint para criar grupos que correspondam aos roles configurados no IIQ.

# COMMAND ----------

# Passo 1: Criar grupo analistas_ssma
url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups"

payload = {
    "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
    "displayName": GRUPO_DISPLAY_NAME
}

response = requests.post(url, headers=HEADERS, json=payload)
print_response("Criar grupo analistas_ssma", response)

# Salvar o ID do grupo para uso nos próximos passos
if response.status_code in [200, 201]:
    GRUPO_ID = response.json().get("id")
    print(f"✅ Grupo criado com ID: {GRUPO_ID}")
else:
    # Se o grupo já existir, buscar o ID
    print("⚠️  Grupo pode já existir. Buscando ID...")
    search_url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups?filter=displayName eq \"{GRUPO_DISPLAY_NAME}\""
    search_resp = requests.get(search_url, headers=HEADERS)
    resources = search_resp.json().get("Resources", [])
    if resources:
        GRUPO_ID = resources[0]["id"]
        print(f"✅ Grupo encontrado com ID: {GRUPO_ID}")
    else:
        print("❌ Erro ao criar/encontrar grupo.")
        GRUPO_ID = None

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 2 — Criar Usuários no Workspace (SCIM API)
# MAGIC Provisiona os usuários da Eneva no workspace Databricks.
# MAGIC
# MAGIC **Endpoint:** `POST /api/2.0/preview/scim/v2/Users`
# MAGIC
# MAGIC > No cenário TO-BE, o SailPoint chamará este endpoint automaticamente quando um novo colaborador precisar de acesso ao Databricks.

# COMMAND ----------

# Passo 2: Criar usuários no workspace
url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Users"

usuarios_criados = {}

for usuario in USUARIOS_ENEVA:
    payload = {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "userName": usuario["email"],
        "displayName": usuario["nome"],
        "active": True
    }

    response = requests.post(url, headers=HEADERS, json=payload)
    print_response(f"Criar usuário: {usuario['nome']} ({usuario['email']})", response)

    if response.status_code in [200, 201]:
        user_id = response.json().get("id")
        usuarios_criados[usuario["email"]] = user_id
        print(f"   ✅ ID do usuário: {user_id}\n")
    elif response.status_code == 409:
        # Usuário já existe, buscar ID
        search_url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Users?filter=userName eq \"{usuario['email']}\""
        search_resp = requests.get(search_url, headers=HEADERS)
        resources = search_resp.json().get("Resources", [])
        if resources:
            user_id = resources[0]["id"]
            usuarios_criados[usuario["email"]] = user_id
            print(f"   ⚠️  Usuário já existe. ID: {user_id}\n")

print(f"\n✅ Total de usuários provisionados: {len(usuarios_criados)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 3 — Adicionar Usuários ao Grupo (SCIM API)
# MAGIC Adiciona cada usuário da Eneva ao grupo `analistas_ssma`.
# MAGIC
# MAGIC **Endpoint:** `PATCH /api/2.0/preview/scim/v2/Groups/{id}`
# MAGIC
# MAGIC > **Este é o passo principal que o SailPoint executará** após a aprovação no workflow. A operação `add` no PATCH adiciona membros ao grupo sem remover os existentes.

# COMMAND ----------

# Passo 3: Adicionar usuários ao grupo analistas_ssma
url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups/{GRUPO_ID}"

# Montar a lista de membros para adicionar
members_to_add = [{"value": uid} for uid in usuarios_criados.values()]

payload = {
    "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
    "Operations": [
        {
            "op": "add",
            "path": "members",
            "value": members_to_add
        }
    ]
}

response = requests.patch(url, headers=HEADERS, json=payload)
print_response(f"Adicionar {len(members_to_add)} usuários ao grupo {GRUPO_DISPLAY_NAME}", response)

if response.status_code in [200, 204]:
    print(f"✅ Todos os usuários foram adicionados ao grupo {GRUPO_DISPLAY_NAME}")
    for email, uid in usuarios_criados.items():
        print(f"   → {email} (ID: {uid})")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 4 — Conceder Permissões ao Grupo no Unity Catalog (Grants API)
# MAGIC Atribui permissões de leitura (`SELECT`, `USE`) ao grupo sobre o catálogo federado do BigQuery.
# MAGIC
# MAGIC **Endpoints:**
# MAGIC - `PATCH /api/2.1/unity-catalog/permissions/catalog/{name}`
# MAGIC - `PATCH /api/2.1/unity-catalog/permissions/schema/{name}`
# MAGIC
# MAGIC > No cenário TO-BE, estas permissões serão pré-configuradas. O SailPoint apenas precisará adicionar o usuário ao grupo correto, e as permissões serão herdadas automaticamente.

# COMMAND ----------

# Passo 4: Conceder permissões ao grupo no Unity Catalog

# 4a. Permissão USE CATALOG no catálogo federado (Foreign Catalog do BigQuery)
CATALOGO_FEDERADO = "bigquery_eneva"  # Nome do Foreign Catalog criado na POC

url_catalog = f"{DATABRICKS_HOST}/api/2.1/unity-catalog/permissions/catalog/{CATALOGO_FEDERADO}"

payload_catalog = {
    "changes": [
        {
            "principal": GRUPO_DISPLAY_NAME,
            "add": ["USE_CATALOG"]
        }
    ]
}

response = requests.patch(url_catalog, headers=HEADERS, json=payload_catalog)
print_response(f"GRANT USE_CATALOG em {CATALOGO_FEDERADO} para {GRUPO_DISPLAY_NAME}", response)

# 4b. Permissão USE SCHEMA + SELECT em schema específico
SCHEMA_SSMA = f"{CATALOGO_FEDERADO}.ssma_refined"

url_schema = f"{DATABRICKS_HOST}/api/2.1/unity-catalog/permissions/schema/{SCHEMA_SSMA}"

payload_schema = {
    "changes": [
        {
            "principal": GRUPO_DISPLAY_NAME,
            "add": ["USE_SCHEMA", "SELECT"]
        }
    ]
}

response = requests.patch(url_schema, headers=HEADERS, json=payload_schema)
print_response(f"GRANT USE_SCHEMA + SELECT em {SCHEMA_SSMA} para {GRUPO_DISPLAY_NAME}", response)

print(f"✅ Permissões configuradas:")
print(f"   → USE_CATALOG em {CATALOGO_FEDERADO}")
print(f"   → USE_SCHEMA + SELECT em {SCHEMA_SSMA}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 5 — Validar Acesso Efetivo (Verificação)
# MAGIC Consulta a API para confirmar que os usuários estão no grupo e que as permissões foram aplicadas corretamente.
# MAGIC
# MAGIC **Endpoints:**
# MAGIC - `GET /api/2.0/preview/scim/v2/Groups/{id}` — Lista membros do grupo
# MAGIC - `GET /api/2.1/unity-catalog/permissions/catalog/{name}` — Lista permissões do catálogo
# MAGIC
# MAGIC > No cenário TO-BE, o SailPoint executará esta validação automaticamente após cada provisionamento para confirmar sucesso.

# COMMAND ----------

# Passo 5a: Validar membros do grupo
url_grupo = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups/{GRUPO_ID}"

response = requests.get(url_grupo, headers=HEADERS)
print_response(f"Listar membros do grupo {GRUPO_DISPLAY_NAME}", response)

if response.status_code == 200:
    members = response.json().get("members", [])
    print(f"✅ O grupo {GRUPO_DISPLAY_NAME} possui {len(members)} membros:")
    for m in members:
        print(f"   → {m.get('display', 'N/A')} (ID: {m.get('value')})")

# COMMAND ----------

# Passo 5b: Validar permissões no catálogo
url_perms = f"{DATABRICKS_HOST}/api/2.1/unity-catalog/permissions/catalog/{CATALOGO_FEDERADO}"

response = requests.get(url_perms, headers=HEADERS)
print_response(f"Listar permissões do catálogo {CATALOGO_FEDERADO}", response)

if response.status_code == 200:
    assignments = response.json().get("privilege_assignments", [])
    for a in assignments:
        if a.get("principal") == GRUPO_DISPLAY_NAME:
            print(f"✅ Permissões de {GRUPO_DISPLAY_NAME}:")
            for p in a.get("privileges", []):
                print(f"   → {p}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 6 — Simular Revogação de Acesso (Offboarding)
# MAGIC Remove um usuário do grupo, simulando o fluxo de revogação que o SailPoint executará em caso de desligamento ou mudança de função.
# MAGIC
# MAGIC **Endpoint:** `PATCH /api/2.0/preview/scim/v2/Groups/{id}`
# MAGIC
# MAGIC > No cenário TO-BE, o SailPoint chamará este endpoint automaticamente quando o Lifecycle Manager detectar um evento de desligamento ou transferência.

# COMMAND ----------

# Passo 6: Remover um usuário do grupo (simulação de revogação)
# Exemplo: revogar acesso de andrea.medeiros@eneva.com.br

EMAIL_REVOGAR = "andrea.medeiros@eneva.com.br"
USER_ID_REVOGAR = usuarios_criados.get(EMAIL_REVOGAR)

if USER_ID_REVOGAR:
    url = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups/{GRUPO_ID}"

    payload = {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [
            {
                "op": "remove",
                "path": f"members[value eq \"{USER_ID_REVOGAR}\"]"
            }
        ]
    }

    response = requests.patch(url, headers=HEADERS, json=payload)
    print_response(f"Revogar acesso de {EMAIL_REVOGAR} do grupo {GRUPO_DISPLAY_NAME}", response)

    if response.status_code in [200, 204]:
        print(f"✅ Acesso de {EMAIL_REVOGAR} revogado com sucesso.")
        print(f"   O usuário não tem mais acesso aos dados de SSMA via grupo {GRUPO_DISPLAY_NAME}.")
else:
    print(f"⚠️  Usuário {EMAIL_REVOGAR} não encontrado. Execute os passos anteriores primeiro.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Passo 7 — Verificação Pós-Revogação
# MAGIC Confirma que o usuário foi removido do grupo com sucesso.

# COMMAND ----------

# Passo 7: Verificar que o usuário foi removido
url_grupo = f"{DATABRICKS_HOST}/api/2.0/preview/scim/v2/Groups/{GRUPO_ID}"

response = requests.get(url_grupo, headers=HEADERS)

if response.status_code == 200:
    members = response.json().get("members", [])
    member_ids = [m.get("value") for m in members]

    print(f"Membros atuais do grupo {GRUPO_DISPLAY_NAME}: {len(members)}")
    for m in members:
        print(f"   → {m.get('display', 'N/A')} (ID: {m.get('value')})")

    if USER_ID_REVOGAR and USER_ID_REVOGAR not in member_ids:
        print(f"\n✅ Confirmado: {EMAIL_REVOGAR} NÃO está mais no grupo.")
    elif USER_ID_REVOGAR:
        print(f"\n❌ Atenção: {EMAIL_REVOGAR} ainda aparece no grupo.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Resumo — APIs Utilizadas (Referência para SailPoint)
# MAGIC
# MAGIC | Passo | Operação | Método | Endpoint | Uso pelo SailPoint |
# MAGIC |-------|----------|--------|----------|---------------------|
# MAGIC | 1 | Criar grupo | `POST` | `/api/2.0/preview/scim/v2/Groups` | Criar grupos correspondentes a roles |
# MAGIC | 2 | Criar usuário | `POST` | `/api/2.0/preview/scim/v2/Users` | Provisionar novos colaboradores |
# MAGIC | 3 | Adicionar ao grupo | `PATCH` | `/api/2.0/preview/scim/v2/Groups/{id}` | **Provisionamento principal** |
# MAGIC | 4 | Conceder permissões | `PATCH` | `/api/2.1/unity-catalog/permissions/{type}/{name}` | Pré-configurado (herança via grupo) |
# MAGIC | 5 | Validar acesso | `GET` | `/api/2.0/preview/scim/v2/Groups/{id}` | Verificação pós-provisionamento |
# MAGIC | 6 | Revogar acesso | `PATCH` | `/api/2.0/preview/scim/v2/Groups/{id}` | Offboarding / mudança de função |
# MAGIC | 7 | Verificar revogação | `GET` | `/api/2.0/preview/scim/v2/Groups/{id}` | Auditoria de revogação |
# MAGIC
# MAGIC ---
# MAGIC
# MAGIC **Conclusão:** Todas as operações de gerenciamento de identidade e acesso são suportadas via REST API com a biblioteca `requests`. O código acima pode ser adaptado diretamente para o conector do SailPoint IdentityIQ, substituindo apenas a camada de autenticação (de PAT para OAuth com Service Principal).
