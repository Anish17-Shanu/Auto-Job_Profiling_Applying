from app.providers.aggregators import (
    AdzunaProvider,
    ArbeitnowProvider,
    JobicyProvider,
    RemoteOkProvider,
    RemotiveProvider,
    RssProvider,
    UsaJobsProvider,
)
from app.providers.base import Provider, ProviderConfigError, ProviderSpec
from app.providers.boards import (
    AshbyProvider,
    GreenhouseProvider,
    LeverProvider,
    RecruiteeProvider,
    SmartRecruitersProvider,
    WorkableProvider,
)
from app.schemas.common import PortalProviderDescriptor

_PROVIDER_CLASSES: dict[str, type[Provider]] = {
    provider.spec.key: provider
    for provider in (
        GreenhouseProvider,
        LeverProvider,
        AshbyProvider,
        WorkableProvider,
        RecruiteeProvider,
        SmartRecruitersProvider,
        RemotiveProvider,
        AdzunaProvider,
        UsaJobsProvider,
        ArbeitnowProvider,
        JobicyProvider,
        RemoteOkProvider,
        RssProvider,
    )
}

PROVIDERS: dict[str, Provider] = {key: cls() for key, cls in _PROVIDER_CLASSES.items()}


def get_provider(key: str) -> Provider:
    provider = PROVIDERS.get((key or "").strip().lower())
    if provider is None:
        raise ProviderConfigError(f"Unknown job provider '{key}'.")
    return provider


def get_spec(key: str) -> ProviderSpec:
    return get_provider(key).spec


def provider_descriptors() -> list[PortalProviderDescriptor]:
    return [
        PortalProviderDescriptor(
            provider=spec.key,
            label=spec.label,
            description=spec.description,
            supports_ingestion=spec.supports_ingestion,
            supports_direct_apply=spec.supports_direct_apply,
            config_fields=spec.config_fields,
            credential_fields=spec.credential_fields,
            notes=spec.notes,
            docs_url=spec.docs_url,
        )
        for spec in sorted((provider.spec for provider in PROVIDERS.values()), key=lambda item: item.label.lower())
    ]
