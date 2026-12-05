from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal
import re

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator

from .models import CriterioAlternativaRota, Perfil, Prioridade, StatusEntrega, StatusPedido, StatusVeiculo, StatusRota, TipoEventoRota, TipoVeiculo


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class GeocodeResultIn(BaseModel):
    """Resultado da geocodificação de um endereço."""
    success: bool
    endereco_formatado: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    place_id: str | None = None
    error: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    senha: str


class OrganizacaoResumo(ORMModel):
    id: int
    nome: str


class VeiculoResumo(ORMModel):
    id: int
    placa: str
    modelo: str
    marca: str


class MotoristaResumo(ORMModel):
    id: int
    nome: str
    email: EmailStr
    perfil: Perfil


class ResumoDiarioVeiculo(ORMModel):
    id: int
    placa: str
    marca: str
    modelo: str


class ResumoDiarioRota(ORMModel):
    id: int
    nome: str
    status: StatusRota
    progresso_percentual: int


class ResumoDiarioMotorista(BaseModel):
    data: date
    entregas_concluidas_hoje: int
    entregas_nao_entregues_hoje: int
    entregas_pendentes: int
    rotas_concluidas_hoje: int
    distancia_hoje_km: float
    tempo_em_rota_hoje_minutos: int
    veiculo_atual: ResumoDiarioVeiculo | None = None
    rota_atual: ResumoDiarioRota | None = None


class UsuarioOut(ORMModel):
    id: int
    nome: str
    email: EmailStr
    telefone: str | None
    perfil: Perfil
    ativo: bool
    organizacao_id: int | None
    organizacao: OrganizacaoResumo | None = None


class TokenOut(BaseModel):
    token: str
    usuario: UsuarioOut


class UsuarioCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    senha: str = Field(min_length=6)
    telefone: str | None = None
    perfil: Perfil
    organizacao_id: int | None = None

    @field_validator("nome", "telefone", mode="before")
    @classmethod
    def strip_user_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class UsuarioUpdate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr
    senha: str | None = Field(default=None, min_length=6)
    telefone: str | None = None
    perfil: Perfil
    organizacao_id: int | None = None

    @field_validator("nome", "senha", "telefone", mode="before")
    @classmethod
    def strip_user_update_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class StatusIn(BaseModel):
    ativo: bool


class UsuarioDeleteIn(BaseModel):
    senha: str | None = None


class UsuarioStatusIn(BaseModel):
    ativo: bool
    senha: str | None = None


class OrganizacaoCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    cnpj: str
    email: EmailStr
    telefone: str | None = None
    endereco: str | None = None
    endereco_id: int | None = None
    ativo: bool = True

    @field_validator("nome", "endereco", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("cnpj")
    @classmethod
    def validate_cnpj(cls, value):
        digits = re.sub(r"\D", "", value or "")
        if len(digits) != 14:
            raise ValueError("CNPJ deve ter 14 dígitos")
        return digits

    @field_validator("telefone", mode="before")
    @classmethod
    def normalize_phone(cls, value):
        if value is None:
            return None
        digits = re.sub(r"\D", "", value)
        if digits == "":
            return None
        if not 10 <= len(digits) <= 11:
            raise ValueError("Telefone deve ter 10 ou 11 dígitos")
        return digits


class OrganizacaoOut(OrganizacaoCreate, ORMModel):
    id: int
    criado_em: datetime
    atualizado_em: datetime
    endereco_id: int | None = None


class VeiculoCreate(BaseModel):
    placa: str = Field(min_length=5, max_length=10)
    modelo: str = Field(min_length=2, max_length=150)
    marca: str = Field(min_length=2, max_length=150)
    ano: int = Field(ge=1900, le=datetime.now().year + 1)
    cor: str = Field(min_length=2, max_length=50)
    capacidade_carga: Decimal = Field(default=Decimal("0"), ge=0)
    capacidade_volume: Decimal = Field(default=Decimal("0"), ge=0)
    tipo: TipoVeiculo
    status: StatusVeiculo = StatusVeiculo.DISPONIVEL
    quilometragem: int = Field(default=0, ge=0)
    ativo: bool = True
    organizacao_id: int | None = None
    motorista_id: int | None = None

    @field_validator("placa", "modelo", "marca", "cor", mode="before")
    @classmethod
    def strip_vehicle_text(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("placa")
    @classmethod
    def validate_plate(cls, value):
        if not isinstance(value, str):
            raise ValueError("Placa inválida")
        plate = re.sub(r"[^A-Za-z0-9]", "", value).upper()
        if len(plate) < 5 or len(plate) > 10:
            raise ValueError("Placa deve conter entre 5 e 10 caracteres alfanuméricos")
        return plate


class VeiculoUpdate(VeiculoCreate):
    pass


class VeiculoOut(ORMModel):
    id: int
    placa: str
    modelo: str
    marca: str
    ano: int
    cor: str
    capacidade_carga: Decimal
    capacidade_volume: Decimal
    tipo: TipoVeiculo
    status: StatusVeiculo
    quilometragem: int
    ativo: bool
    organizacao_id: int
    motorista_id: int | None
    criado_em: datetime
    atualizado_em: datetime


class RotaEntregaIn(BaseModel):
    entrega_id: int
    ordem_visita: int = Field(default=0, ge=0)
    sequencia_otimizada: int | None = None
    prioridade: Prioridade | None = None
    janela_inicio: datetime | None = None
    janela_fim: datetime | None = None
    tempo_estacionamento: int | None = None
    peso: Decimal | None = None
    volume: Decimal | None = None


class RotaEntregaOut(RotaEntregaIn, ORMModel):
    id: int
    rota_id: int
    status: str | None = None


class RotaHistoricoOut(ORMModel):
    id: int
    evento: TipoEventoRota
    status_anterior: str | None
    status_novo: str | None
    observacao: str | None
    entrega_id: int | None
    alterado_por: int
    criado_em: datetime


class RotaAlternativaOut(ORMModel):
    id: int
    rota_id: int
    criterio: CriterioAlternativaRota
    distancia_prevista: float
    duracao_prevista: float
    route_geometry: str | None
    sequencia: list[int]
    procedencia: Literal["GOOGLE", "FALLBACK"] | None = None
    metricas_estimadas: bool | None = None
    recomendada: bool = False
    selecionada: bool = False
    equivalente: bool = False


class AlternativaRecomendacaoIn(BaseModel):
    criterio: CriterioAlternativaRota


class AlternativaSelecaoIn(BaseModel):
    alternativa_id: int | None = None
    criterio: CriterioAlternativaRota | None = None


class RotaCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    descricao: str | None = None
    organizacao_id: int
    veiculo_id: int | None = None
    motorista_id: int | None = None
    status: StatusRota = StatusRota.OTIMIZANDO
    data_planejada: datetime | None = None
    data_inicio: datetime | None = None
    data_conclusao: datetime | None = None
    origem_endereco_id: int | None = None
    destino_endereco_id: int | None = None
    distancia_prevista: Decimal = Field(default=Decimal("0"), ge=0)
    duracao_prevista: Decimal = Field(default=Decimal("0"), ge=0)
    distancia_real: Decimal = Field(default=Decimal("0"), ge=0)
    duracao_real: Decimal = Field(default=Decimal("0"), ge=0)
    progresso_percentual: int = Field(default=0, ge=0, le=100)
    quilometragem_inicial: int | None = None
    quilometragem_final: int | None = None
    combustivel_inicial: Decimal | None = None
    combustivel_final: Decimal | None = None
    google_route_id: str | None = None
    google_optimization_request_id: str | None = None
    route_geometry: str | None = None
    observacoes: str | None = None
    entregas: list[RotaEntregaIn] = Field(default_factory=list)


class RotaGerarIn(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    descricao: str | None = None
    organizacao_id: int | None = None
    veiculo_id: int | None = None
    motorista_id: int | None = None
    pedido_ids: list[int] = Field(min_length=1, max_length=100)
    pontos_coleta_ids: list[int] = Field(default_factory=list, max_length=100)
    status: StatusRota = StatusRota.OTIMIZANDO
    data_planejada: datetime | None = None
    progresso_percentual: int = Field(default=0, ge=0, le=100)
    observacoes: str | None = None

    @field_validator("nome", "descricao", "observacoes", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("progresso_percentual", mode="before")
    @classmethod
    def validate_progress(cls, value):
        if value is None:
            return 0
        return value


class RotaUpdate(RotaCreate):
    pass


class RotaStatusIn(BaseModel):
    status: StatusRota
    evento: TipoEventoRota | None = None
    observacao: str | None = None
    entrega_id: int | None = None
    distancia_real: Decimal | None = None
    duracao_real: Decimal | None = None
    progresso_percentual: int | None = Field(default=None, ge=0, le=100)
    quilometragem_final: int | None = None
    combustivel_final: Decimal | None = None


class RotaPosicaoCreate(BaseModel):
    latitude: Decimal
    longitude: Decimal
    timestamp: datetime
    velocidade: Decimal | None = None
    heading: Decimal | None = None
    accuracy: Decimal | None = None
    endereco: str | None = Field(default=None, max_length=512)
    provider: str | None = Field(default=None, max_length=50)
    motorista_id: int | None = None
    veiculo_id: int | None = None

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value):
        now = datetime.now(timezone.utc)
        if value.utcoffset() is None:
            # Clientes antigos enviam UTC ou hora local sem indicar o fuso.
            now = max(now.replace(tzinfo=None), datetime.now())
        if value > now + timedelta(minutes=5):
            raise ValueError("timestamp não pode estar no futuro")
        return value

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, value):
        if value < -90 or value > 90:
            raise ValueError("latitude deve estar entre -90 e 90")
        return value

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, value):
        if value < -180 or value > 180:
            raise ValueError("longitude deve estar entre -180 e 180")
        return value

    @field_validator("endereco", "provider", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value


class RotaPosicaoOut(ORMModel):
    id: int
    rota_id: int
    latitude: Decimal
    longitude: Decimal
    timestamp: datetime
    velocidade: Decimal | None = None
    heading: Decimal | None = None
    accuracy: Decimal | None = None
    endereco: str | None = None
    provider: str | None = None
    motorista_id: int | None = None
    veiculo_id: int | None = None


class RotaOptimizationOut(BaseModel):
    optimized_order: list[int]
    ordered_waypoints: list[dict[str, Any]] | None = None
    distance_meters: int | None = None
    duration_seconds: int | None = None
    encoded_polyline: str | None = None
    google_route_id: str | None = None
    google_optimization_request_id: str | None = None
    procedencia: Literal["GOOGLE", "FALLBACK"] | None = None
    metricas_estimadas: bool | None = None


class RotaOut(ORMModel):
    id: int
    nome: str
    descricao: str | None
    organizacao_id: int
    organizacao: OrganizacaoResumo | None = None
    veiculo_id: int | None
    veiculo: VeiculoResumo | None = None
    motorista_id: int | None
    motorista: MotoristaResumo | None = None
    status: StatusRota
    data_planejada: datetime | None
    data_inicio: datetime | None
    data_conclusao: datetime | None
    origem_endereco_id: int | None
    destino_endereco_id: int | None
    carga_confirmada: bool = False
    distancia_prevista: float = Field(default=0.0, ge=0, validation_alias=AliasChoices("distancia_do_plano", "distancia_prevista"))
    duracao_prevista: float = Field(default=0.0, ge=0, validation_alias=AliasChoices("duracao_do_plano", "duracao_prevista"))
    distancia_real: float = Field(default=0.0, ge=0)
    duracao_real: float = Field(default=0.0, ge=0)
    progresso_percentual: int
    quilometragem_inicial: int | None
    quilometragem_final: int | None
    combustivel_inicial: Decimal | None
    combustivel_final: Decimal | None
    google_route_id: str | None
    google_optimization_request_id: str | None
    route_geometry: str | None = Field(validation_alias=AliasChoices("geometria_do_plano", "route_geometry"))
    observacoes: str | None
    criado_em: datetime
    atualizado_em: datetime
    alternativa_recomendada_id: int | None = None
    alternativa_escolhida_id: int | None = None
    alternativa_escolhida_por: int | None = None
    alternativa_escolhida_em: datetime | None = None
    procedencia: Literal["GOOGLE", "FALLBACK"] | None = None
    metricas_estimadas: bool | None = None
    alternativas: list[RotaAlternativaOut] | None = None
    entregas: list[RotaEntregaOut] | None = None
    historico: list[RotaHistoricoOut] | None = None
    alternativas_equivalentes: bool = False
    pode_iniciar: bool = False


class ClienteCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    cpf_cnpj: str | None = None
    email: EmailStr | None = None
    telefone: str | None = None
    observacoes: str | None = None

    @field_validator("nome", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("cpf_cnpj", "email", "telefone", "observacoes", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("cpf_cnpj")
    @classmethod
    def validate_document(cls, value):
        if value is None:
            return value
        digits = re.sub(r"\D", "", value)
        if len(digits) not in (11, 14):
            raise ValueError("CPF/CNPJ deve ter 11 ou 14 dígitos")
        return digits

    @field_validator("telefone")
    @classmethod
    def validate_phone(cls, value):
        if value is None:
            return value
        digits = re.sub(r"\D", "", value)
        if not 10 <= len(digits) <= 11:
            raise ValueError("Telefone deve ter 10 ou 11 dígitos")
        return digits


class ClienteOut(ClienteCreate, ORMModel):
    id: int
    ativo: bool


class EnderecoCreate(BaseModel):
    logradouro: str = Field(min_length=2, max_length=150)
    numero: str = Field(min_length=1, max_length=20)
    complemento: str | None = None
    bairro: str = Field(min_length=2, max_length=100)
    cidade: str = Field(min_length=2, max_length=100)
    estado: str = Field(min_length=2, max_length=2)
    cep: str = Field(min_length=8, max_length=10)
    referencia: str | None = None
    tipo: str = "OUTRO"
    cliente_id: int | None = None
    organizacao_id: int | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    pais: str | None = None
    endereco_formatado: str | None = None
    place_id: str | None = None
    principal: bool = False

    @field_validator("logradouro", "numero", "complemento", "bairro", "cidade", "estado", "cep", "referencia", "tipo", mode="before")
    @classmethod
    def strip_address_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("estado")
    @classmethod
    def normalize_state(cls, value):
        return value.upper()

    @field_validator("cep")
    @classmethod
    def normalize_zip_code(cls, value):
        digits = re.sub(r"\D", "", value)
        if len(digits) != 8:
            raise ValueError("CEP deve ter 8 dígitos")
        return digits

    @field_validator("tipo")
    @classmethod
    def validate_address_type(cls, value):
        value = value.upper()
        if value not in {"ORIGEM", "DESTINO", "OUTRO"}:
            raise ValueError("Tipo deve ser ORIGEM, DESTINO ou OUTRO")
        return value


class EnderecoOut(EnderecoCreate, ORMModel):
    id: int
    cliente_id: int | None = None
    organizacao_id: int | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    pais: str | None = None
    endereco_formatado: str | None = None
    place_id: str | None = None
    principal: bool = False


class ProdutoCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    descricao: str | None = None
    peso: Decimal = Field(default=Decimal("0"), ge=0)
    volume: Decimal = Field(default=Decimal("0"), ge=0)
    valor_declarado: Decimal = Field(default=Decimal("0"), ge=0)

    @field_validator("nome", "descricao", mode="before")
    @classmethod
    def strip_product_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class ProdutoOut(ProdutoCreate, ORMModel):
    id: int
    ativo: bool


class PedidoItemIn(BaseModel):
    produto_id: int
    quantidade: int = Field(ge=1)
    valor_unitario: Decimal = Field(ge=0)
    observacoes: str | None = None


class PedidoItemOut(PedidoItemIn, ORMModel):
    id: int
    pedido_id: int


class PedidoCreate(BaseModel):
    cliente_id: int
    organizacao_id: int | None = None
    endereco_entrega_id: int | None = None
    prioridade: Prioridade = Prioridade.NORMAL
    forma_pagamento: str | None = None
    observacoes: str | None = None
    itens: list[PedidoItemIn] = Field(min_length=1)


class PedidoOut(ORMModel):
    id: int
    cliente_id: int
    organizacao_id: int | None
    endereco_entrega_id: int | None
    numero_pedido: str
    status: StatusPedido
    prioridade: Prioridade
    forma_pagamento: str | None
    valor_total: Decimal
    observacoes: str | None
    criado_em: datetime


class PedidoStatusIn(BaseModel):
    status: StatusPedido


class EntregaCreate(BaseModel):
    pedido_id: int
    entregador_id: int | None = None
    endereco_origem_id: int
    endereco_destino_id: int
    previsao_saida: datetime | None = None
    previsao_entrega: datetime | None = None
    observacoes: str | None = None


class EntregaOut(ORMModel):
    id: int
    pedido_id: int
    entregador_id: int | None
    endereco_origem_id: int
    endereco_destino_id: int
    status: StatusEntrega
    previsao_saida: datetime | None
    previsao_entrega: datetime | None
    data_coleta: datetime | None
    data_entrega: datetime | None
    observacoes: str | None
    criado_em: datetime


class DashboardStatusCount(BaseModel):
    status: StatusEntrega
    quantidade: int


class DashboardLabelCount(BaseModel):
    nome: str
    quantidade: int


class DashboardDailyEvolutionItem(BaseModel):
    data: date
    quantidade: int


class DashboardDeliveryItem(BaseModel):
    id: int
    pedido_id: int
    entregador_id: int | None
    status: StatusEntrega
    previsao_entrega: datetime | None
    data_entrega: datetime | None
    criado_em: datetime


class DashboardRouteItem(BaseModel):
    id: int
    nome: str
    status: StatusRota
    data_planejada: datetime | None
    veiculo_id: int | None
    motorista_id: int | None
    organizacao_id: int


class DashboardOut(BaseModel):
    total_entregas: int
    entregas_hoje: int
    entregas_concluidas: int
    entregas_andamento: int
    entregas_atrasadas: int
    rotas_em_execucao: int
    veiculos_disponiveis: int
    motoristas_ativos: int
    entregas_por_status: list[DashboardStatusCount]
    entregas_por_motorista: list[DashboardLabelCount]
    entregas_por_veiculo: list[DashboardLabelCount]
    evolucao_diaria_entregas: list[DashboardDailyEvolutionItem]
    ultimas_entregas: list[DashboardDeliveryItem]
    proximas_rotas: list[DashboardRouteItem]


class AtribuirIn(BaseModel):
    entregador_id: int


class EntregaStatusIn(BaseModel):
    status: StatusEntrega
    observacao: str | None = None


class OcorrenciaIn(BaseModel):
    tipo: str = Field(min_length=2, max_length=100)
    descricao: str = Field(min_length=5)

    @field_validator("tipo", "descricao", mode="before")
    @classmethod
    def strip_incident_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class OcorrenciaOut(OcorrenciaIn, ORMModel):
    id: int
    entrega_id: int
    registrado_por: int
    criado_em: datetime


class ComprovanteIn(BaseModel):
    nome_recebedor: str = Field(min_length=2)
    documento_recebedor: str | None = None
    observacao: str | None = None

    @field_validator("nome_recebedor", "documento_recebedor", "observacao", mode="before")
    @classmethod
    def normalize_receipt_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("nome_recebedor")
    @classmethod
    def validate_recipient_name(cls, value):
        if value is None or len(value) < 2:
            raise ValueError("Nome do recebedor deve possuir pelo menos 2 caracteres")
        return value

    @field_validator("documento_recebedor")
    @classmethod
    def validate_recipient_document(cls, value):
        if value is not None and len(value) < 3:
            raise ValueError("Documento do recebedor deve possuir pelo menos 3 caracteres")
        return value


class ComprovanteOut(ComprovanteIn, ORMModel):
    id: int
    entrega_id: int
    criado_por: int
    criado_em: datetime
