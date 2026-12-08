<div align="center">

# 🚚 Rota Inteligente

**Planejamento logístico, otimização de rotas e rastreamento de entregas em tempo real.**

[![Python](https://img.shields.io/badge/Python-3-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Flet](https://img.shields.io/badge/Flet-0.27.3-02569B?style=for-the-badge)](https://flet.dev/)
[![Azure](https://img.shields.io/badge/Microsoft_Azure-Cloud-0078D4?style=for-the-badge)](https://azure.microsoft.com/)

![Windows](https://img.shields.io/badge/Windows-x64-0078D4?style=flat-square)
![Android](https://img.shields.io/badge/Android-APK-3DDC84?style=flat-square&logo=android&logoColor=white)
![Tests](https://img.shields.io/badge/Testes-452_aprovados-2EA44F?style=flat-square)
![Status](https://img.shields.io/badge/Status-Versão_acadêmica_validada-2EA44F?style=flat-square)
[![License](https://img.shields.io/badge/Licença-MIT-blue?style=flat-square)](LICENSE)

**Trabalho de Conclusão de Curso — Ciência da Computação · 2026**

[Visão geral](#visão-geral) • [Funcionalidades](#funcionalidades) • [Arquitetura](#arquitetura) • [Demonstração](#demonstração) • [Instalação](#instalação-e-execução) • [Testes](#testes) • [Autores](#autores)

</div>

---

## Visão geral

O **Rota Inteligente** é um sistema de roteirização logística desenvolvido como Trabalho de Conclusão de Curso (TCC), com o objetivo de centralizar o planejamento, a execução e o acompanhamento de entregas.

A plataforma permite que empresas organizem pedidos, veículos e motoristas, gerem alternativas de rota utilizando os serviços do Google Maps Platform e acompanhem o progresso operacional por meio de atualizações em tempo real.

O sistema separa a gestão administrativa da operação do motorista, utilizando uma API centralizada na nuvem e aplicativos nativos para Windows e Android.

> **Título do trabalho:** Rota Inteligente: Sistema de Roteirização Logística com Integração à API do Google Maps.

| 🖥️ Gestão no Windows | 📱 Operação no Android | ☁️ Backend na nuvem |
| :--- | :--- | :--- |
| Cadastros, planejamento, rotas e relatórios | Carregamento, execução, entregas e GPS | API REST, WebSocket, autenticação e persistência |

## Funcionalidades

| Módulo | Recursos |
| :--- | :--- |
| 📊 Dashboard | Indicadores operacionais, acompanhamento de entregas, rotas e veículos |
| 🏢 Organizações | Cadastro, endereços e definição de endereço principal |
| 👥 Usuários | Controle de acesso, ativação, perfis e associação à organização |
| 👤 Clientes | Cadastro e gerenciamento de endereços de entrega |
| 📦 Produtos e pedidos | Catálogo, itens de pedido, prioridade e integração com entregas |
| 🚚 Veículos | Cadastro, tipo, situação e associação operacional |
| 📋 Entregas | Status, histórico, ocorrências e comprovantes |
| 🛣️ Rotas | Geração de alternativas, recomendação, seleção, atribuição e execução |
| 📍 Rastreamento | Captura de GPS, armazenamento de posições e atualizações via WebSocket |
| 📈 Relatórios | Consultas e indicadores da operação logística |

### Perfis de acesso

| Perfil | Responsabilidade |
| :--- | :--- |
| **ADMIN** | Administração global do sistema, organizações, usuários e operações |
| **GESTOR** | Gestão operacional dentro da própria organização |
| **MOTORISTA** | Consulta de rotas atribuídas, confirmação de carga, execução, atualização de entregas e GPS |

O domínio também prevê o perfil `CLIENTE`, sem fluxo operacional completo nesta versão.

## Arquitetura

```mermaid
flowchart TD
    W[Windows - Flet] -->|HTTPS / WSS| API[FastAPI - Azure App Service]
    A[Android - Flet] -->|HTTPS / WSS| API
    API -->|SQLAlchemy / ODBC| DB[(Azure SQL Database)]
    API --> GEO[Geocodificação]
    API --> R[Google Routes API]
    API --> O[Google Route Optimization API]
    A --> GPS[GPS do dispositivo]
    W --> M[MapTiler]
    A --> M
```

### Tecnologias

| Camada | Tecnologias |
| :--- | :--- |
| Backend | Python, FastAPI, Uvicorn, Pydantic, httpx, requests |
| Frontend | Flet 0.27.3, flet-map, flet-geolocator, websockets |
| Banco de dados | SQL Server, Azure SQL Database, SQLAlchemy 2.x, Alembic, pyodbc, ODBC Driver 18 |
| Segurança | JWT, Argon2, OAuth 2.0, autorização por perfil |
| Serviços geográficos | Google Routes, Google Route Optimization, Google Geocoding (configurável), Nominatim, MapTiler |
| Infraestrutura | Azure App Service, Azure SQL Serverless, GitHub Actions, OIDC |
| Testes | pytest, SQLite temporário e mocks de integrações externas |

## Otimização de rotas

```mermaid
flowchart TD
    P[Pedidos e entregas] --> C[Criação da rota]
    C --> G[Geração de alternativas]
    G --> R[Mais rápida]
    G --> S[Mais curta]
    R --> E[Recomendação e seleção]
    S --> E
    E --> V[Motorista e veículo atribuídos]
    V --> L[Confirmação da carga]
    L --> X[Execução e rastreamento]
    X --> F[Conclusão e histórico]
```

*Fluxo conceitual: a atribuição e a seleção obedecem às regras operacionais da API.*

### Integrações geográficas

| Serviço | Responsabilidade | Situação na homologação |
| :--- | :--- | :--- |
| Google Route Optimization API | Determinar a sequência de visitas via `optimizeTours` | Validada |
| Google Routes API | Calcular distância, duração e geometria via `computeRoutes` | Validada |
| Nominatim | Converter endereços em coordenadas | Configurado para a demonstração |
| Google Geocoding API | Provedor alternativo de geocodificação | Configurável; teste bloqueado por faturamento |
| MapTiler | Renderização cartográfica | Implementado |

A autenticação da Route Optimization utiliza uma Service Account e OAuth 2.0 no backend. A credencial pode ser carregada diretamente em memória, sem arquivo físico no servidor.

### Procedência e contingência

O sistema oferece alternativas `MAIS_RAPIDA` e `MAIS_CURTA`. A classificação `GOOGLE` indica que a sequência foi obtida pela otimização oficial e que o cálculo de rota correspondente foi bem-sucedido. Quando a integração não está disponível, a contingência `FALLBACK` mantém a ordem recebida e estima distância por Haversine e duração, sem alegar otimização oficial.

O campo `metricas_estimadas` distingue métricas estimadas das calculadas pelo serviço externo. Esses indicadores não certificam a precisão dos endereços.

### Evidência da homologação externa

Em 8 de dezembro de 2026, o teste isolado no runtime Azure confirmou autenticação OAuth, cálculo de rota e otimização oficial de duas entregas. A sequência enviada `[0, 1]` foi reorganizada para `[1, 0]`, sem entregas omitidas ou duplicadas. O otimizador retornou 2.729 metros e 9 minutos e 43 segundos. Esse ensaio não mede, por si só, a economia em relação à sequência original.

## Rastreamento em tempo real

```mermaid
sequenceDiagram
    participant M as Motorista / Android
    participant B as Backend FastAPI
    participant D as Azure SQL
    participant G as Gestão / Windows
    M->>B: Envio de posição GPS
    B->>D: Persistência da posição
    B-->>G: Atualização via WebSocket
    G->>G: Atualização do acompanhamento
```

O aplicativo do motorista utiliza a localização do dispositivo durante o fluxo operacional. O backend recebe as posições, aplica as regras de autorização e disponibiliza atualizações aos clientes autorizados. Em produção, a comunicação utiliza HTTPS e WSS.

## Demonstração

A versão acadêmica foi compilada para Windows e Android e submetida a testes manuais de ponta a ponta pelos responsáveis pelo projeto.

| Plataforma | Artefato | Utilização |
| :--- | :--- | :--- |
| Windows x64 | `Rota-Inteligente-Windows-x64.zip` | Extrair todo o conteúdo e executar `Iniciar Rota Inteligente.cmd` |
| Android | `Rota-Inteligente-Android.apk` | Instalar o APK e conceder as permissões necessárias de localização |

Os artefatos foram gerados manualmente e utilizam o backend Azure. Sua publicação em GitHub Releases não está confirmada.

## Estrutura do projeto

```text
Rota-Inteligente/
├── backend-api/
│   ├── app/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── security.py
│   │   ├── seed.py
│   │   └── tracking.py
│   ├── migrations/versions/
│   ├── tests/
│   ├── .env.example
│   ├── alembic.ini
│   └── requirements.txt
├── frontend-flet/
│   ├── app/
│   ├── main.py
│   ├── pyproject.toml
│   └── requirements.txt
├── tools/
├── docs/
├── .github/workflows/
├── run.py
├── LICENSE
└── README.md
```

## Instalação e execução

### Pré-requisitos

- Python compatível com as dependências do projeto (backend publicado com Python 3.14; toolchain dos aplicativos com Python 3.12).
- SQL Server local ou banco Azure SQL de desenvolvimento.
- ODBC Driver 18 for SQL Server.
- Git e PowerShell.
- Credenciais próprias para as integrações externas que forem utilizadas.

### 1. Clonar o repositório

```powershell
git clone https://github.com/GustavoTessaro/Rota-Inteligente.git
cd Rota-Inteligente
```

### 2. Configurar o backend

```powershell
cd backend-api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edite o `.env` com uma conexão de desenvolvimento e um segredo JWT próprio. Confira o banco de destino antes de aplicar migrations.

```powershell
alembic upgrade head
uvicorn app.main:app --reload
```

### 3. Executar o frontend

Em outro terminal, a partir da raiz do repositório:

```powershell
cd frontend-flet
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:API_BASE_URL = "http://127.0.0.1:8000/api"
flet run main.py
```

<details>
<summary><b>Execução alternativa pelo launcher</b></summary>

Após configurar as dependências e os ambientes locais, o projeto também disponibiliza o launcher na raiz:

```powershell
python run.py
```

</details>

## Configuração de ambiente

Utilize `backend-api/.env.example` como referência. Nunca copie credenciais de produção para o repositório.

<details>
<summary><b>Variáveis do backend</b></summary>

| Variável | Finalidade |
| :--- | :--- |
| `APP_NAME`, `APP_ENV` | Identificação e ambiente |
| `DATABASE_URL` | Conexão com o banco |
| `JWT_SECRET`, `JWT_EXPIRES_MINUTES` | Assinatura e validade dos tokens |
| `CORS_ORIGINS` | Origens autorizadas |
| `SEED_DATABASE` | Controle da carga de demonstração |
| `GEOCODING_PROVIDER` | Seleção do geocodificador (`google` ou `nominatim`) |
| `NOMINATIM_EMAIL` | Contato opcional do Nominatim |
| `GOOGLE_MAPS_API_KEY` | Chave das APIs Google compatíveis |
| `GOOGLE_MAPS_RESTRICTED_KEY` | Chave restrita opcional |
| `MAPS_DEFAULT_CENTER` | Centro cartográfico padrão |
| `USE_GOOGLE_ROUTE_OPTIMIZATION` | Habilitação da otimização Google |
| `GOOGLE_ROUTE_OPTIMIZATION_PROJECT_ID` | Projeto Google Cloud |
| `GOOGLE_ROUTE_OPTIMIZATION_SCOPE` | Escopo OAuth |
| `GOOGLE_ROUTE_OPTIMIZATION_LOCATION` | Configuração de localização |
| `GOOGLE_ROUTE_OPTIMIZATION_ENDPOINT` | Endpoint alternativo opcional |
| `GOOGLE_ROUTE_OPTIMIZATION_SERVICE_ACCOUNT_JSON` | Credencial JSON carregada em memória |
| `GOOGLE_ROUTE_OPTIMIZATION_SERVICE_ACCOUNT_FILE` | Caminho alternativo da credencial |

O JSON em memória tem precedência sobre o arquivo. Se estiver presente e inválido, não é substituído silenciosamente pela credencial em arquivo. Em produção, utilize App Settings protegidos e restrinja o acesso administrativo.

</details>

<details>
<summary><b>Variáveis do frontend</b></summary>

| Variável | Finalidade |
| :--- | :--- |
| `API_BASE_URL` | URL base da API |
| `MAPTILER_API_KEY` | Chave cartográfica do cliente |
| `ROTA_DESKTOP_LOCAL` | Configuração de execução desktop local |

A URL WebSocket é derivada da URL da API (`http` → `ws`, `https` → `wss`). Chaves destinadas ao backend não devem ser incorporadas aos aplicativos.

</details>

## Banco de dados

O projeto utiliza SQLAlchemy e Alembic, com SQL Server como banco principal e Azure SQL Database no ambiente hospedado. SQLite é utilizado nos testes isolados.

A revisão aplicada na homologação é **`0015_add_route_provenance`**, que acrescenta informações de procedência e métricas estimadas às alternativas de rota.

```powershell
# Executar em backend-api, com o ambiente virtual ativo
alembic current
alembic upgrade head
```

A migration `0014_align_postgresql_enums` possui nome histórico; a implementação atual foi adaptada para SQL Server.

<details>
<summary><b>Seed de desenvolvimento</b></summary>

O seed cria dados de demonstração para testes locais. Execute apenas em um banco descartável ou de desenvolvimento previamente conferido.

```powershell
python -c "from app.database import SessionLocal; from app.seed import seed_database; db=SessionLocal(); seed_database(db); db.close()"
```

Não execute o seed no ambiente de apresentação ou produção sem autorização.

</details>

## Documentação da API

Com o backend local em execução:

| Recurso | Endereço |
| :--- | :--- |
| Swagger UI | [localhost:8000/docs](http://127.0.0.1:8000/docs) |
| ReDoc | [localhost:8000/redoc](http://127.0.0.1:8000/redoc) |
| OpenAPI | [localhost:8000/openapi.json](http://127.0.0.1:8000/openapi.json) |
| Health check | [localhost:8000/health](http://127.0.0.1:8000/health) |

<details>
<summary><b>Principais grupos de endpoints</b></summary>

```text
/api/auth
/api/usuarios
/api/organizacoes
/api/clientes
/api/produtos
/api/pedidos
/api/entregas
/api/veiculos
/api/rotas
/api/relatorios
/api/maps
/ws/tracking
```

As operações protegidas utilizam autenticação Bearer JWT. O health check verifica a disponibilidade da aplicação, não necessariamente a conexão com o banco.

</details>

## Testes

<div align="center">

![Backend](https://img.shields.io/badge/Backend-280_aprovados-2EA44F?style=for-the-badge)
![Frontend](https://img.shields.io/badge/Frontend-172_aprovados-2EA44F?style=for-the-badge)
![Total](https://img.shields.io/badge/Total-452_aprovados-2EA44F?style=for-the-badge)

</div>

| Suíte | Aprovados | Falhas |
| :--- | ---: | ---: |
| Backend | 280 | 0 |
| Frontend | 172 | 0 |
| **Total** | **452** | **0** |

Resultado da validação de 8 de dezembro de 2026, associada à implementação publicada no commit `3592ab1`. Foram registrados dois avisos de depreciação no backend. As suítes foram executadas com rede externa bloqueada; a homologação real dos serviços Google foi realizada separadamente.

A cobertura funcional inclui autenticação, isolamento organizacional, cadastros, pedidos, entregas, rotas, alternativas, credenciais Google, contingência, tracking e WebSocket. Os números representam testes executados, não percentual de cobertura de código.

Execute em cada diretório (`backend-api` e `frontend-flet`), com o respectivo ambiente virtual e dependências de teste instalados:

```powershell
python -m pytest -q
```

## Deploy no Azure

O backend é publicado no Azure App Service por GitHub Actions, com autenticação OIDC.

```mermaid
flowchart LR
    P[Push na main] --> B[Build Python 3.14]
    B --> A[Artefato backend]
    A --> O[Autenticação OIDC]
    O --> D[Azure App Service]
```

Workflow: [main_rota-inteligente-api.yml](.github/workflows/main_rota-inteligente-api.yml).

A publicação inclui somente o backend. Migrations, configuração de segredos, seed e compilação dos aplicativos são operações separadas. O ambiente acadêmico utiliza App Service F1 e Azure SQL Serverless com pausa automática; acessos após inatividade podem apresentar latência de retomada.

## Segurança

- Hash de senhas com Argon2 e autenticação JWT com expiração.
- Autorização por perfil e isolamento de operações por organização.
- Validação de usuários ativos e vínculos operacionais.
- Credenciais Google mantidas no backend; Service Account carregada em memória.
- Comunicação HTTPS/WSS no ambiente hospedado.
- Segredos e bancos locais excluídos dos artefatos de publicação.

Nunca versione `.env`, tokens, senhas, connection strings ou arquivos de Service Account. Configure um `JWT_SECRET` forte e restrinja as chaves externas conforme sua finalidade.

## Limitações e evolução

A versão acadêmica foi validada para demonstração, mas não representa uma certificação de prontidão para produção comercial.

- A geocodificação Google depende da configuração de faturamento e permissões do projeto proprietário da chave.
- O Nominatim público possui limites de uso, identificação, cache e restrições relativas a dados pessoais e aplicações logísticas. A implementação atual precisa de adequação antes de uso operacional contínuo.
- A validação de precisão dos endereços deve ser reforçada: o resolvedor legado pode produzir coordenadas estimadas quando a geocodificação falha. Utilize somente pontos conferidos na demonstração.
- A apresentação de conteúdo retornado pelo Google sobre mapas de terceiros e sua retenção exigem adequação aos termos aplicáveis. A integração cartográfica atual não deve ser interpretada como comprovação de conformidade contratual.
- Melhorias de responsividade administrativa no Android e de apresentação cartográfica permanecem previstas.

Referências: [Política Nominatim](https://operations.osmfoundation.org/policies/nominatim/) · [Termos Google Maps Platform](https://cloud.google.com/maps-platform/terms/maps-service-terms) · [Atribuição OpenStreetMap](https://www.openstreetmap.org/copyright) · [MapTiler](https://www.maptiler.com/copyright/).

## Autores

<div align="center">

| Gustavo Tessaro | Nickael Arruda |
| :---: | :---: |
| [GitHub](https://github.com/GustavoTessaro) | [GitHub](https://github.com/nickael1) |

**Trabalho de Conclusão de Curso — Rota Inteligente · 2026**

</div>

## Licença

Distribuído sob a licença **MIT**, conforme o arquivo [LICENSE](LICENSE).

Copyright (c) 2026 **Edinilson Vida**. O aviso de copyright e os termos da licença original devem ser preservados.

---

<div align="center">

**Rota Inteligente** — Tecnologia aplicada à logística.

</div>
