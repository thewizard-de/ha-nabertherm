"""Sensoren fuer Nabertherm (aus dem Snapshot, je Ofen)."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NaberthermCoordinator

# Snapshot-Parametername -> Sensor-Beschreibung (key = parameters.<key>.value).
# Laufzeiten liefert die API laut Parameter-Feld "unit" in Minuten.
SENSORS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="LeadingZoneProcessTemperature",
        translation_key="ist_temperatur",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="ActSetPoint",
        translation_key="soll_temperatur",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="ActSegmentEndTemp",
        translation_key="segment_zieltemperatur",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
    ),
    SensorEntityDescription(
        key="LeadingZoneProcessPower",
        translation_key="heizleistung",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    SensorEntityDescription(key="ProcessState", translation_key="status_code"),
    SensorEntityDescription(key="ActProgName", translation_key="programm"),
    SensorEntityDescription(key="ProgramNumber", translation_key="programmnummer"),
    SensorEntityDescription(key="ActSegment", translation_key="aktives_segment"),
    SensorEntityDescription(key="ActProgNumSegment", translation_key="segmente_gesamt"),
    SensorEntityDescription(
        key="RemainingRunTime",
        translation_key="restlaufzeit",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
    ),
    SensorEntityDescription(
        key="ProcessRunTime",
        translation_key="laufzeit",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
    ),
    SensorEntityDescription(
        key="RemainingSegmentTime",
        translation_key="restzeit_segment",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
    ),
    SensorEntityDescription(key="ErrorCode", translation_key="fehlercode"),
    SensorEntityDescription(key="HighestPendingWarning", translation_key="hoechste_warnung"),
)

# Zeitpunkt des letzten Controller-Uploads (Top-Level-Feld timeStamp des Snapshots).
# Zeigt, ob die Werte aktuell sind: Ist der Controller offline, bleibt der Zeitpunkt stehen.
TIMESTAMP_SENSOR = SensorEntityDescription(
    key="timeStamp",
    translation_key="letzte_aktualisierung",
    device_class=SensorDeviceClass.TIMESTAMP,
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Je entdecktem Ofen die Sensoren anlegen."""
    coordinator: NaberthermCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    for guid in coordinator.guids:
        for description in SENSORS:
            entities.append(NaberthermSensor(coordinator, guid, description))
        entities.append(NaberthermTimestampSensor(coordinator, guid, TIMESTAMP_SENSOR))
    async_add_entities(entities)


class NaberthermSensor(CoordinatorEntity[NaberthermCoordinator], SensorEntity):
    """Ein Snapshot-Parameter eines Ofens als Sensor."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: NaberthermCoordinator,
        guid: str,
        description: SensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._guid = guid
        self._attr_unique_id = f"{guid}_{description.key}"

    def _snapshot(self) -> dict:
        return (self.coordinator.data or {}).get(self._guid, {}) or {}

    def _param_value(self):
        params = self._snapshot().get("parameters", {}) or {}
        param = params.get(self.entity_description.key)
        return param.get("value") if isinstance(param, dict) else None

    @property
    def device_info(self) -> DeviceInfo:
        snap = self._snapshot()
        params = snap.get("parameters", {}) or {}
        name = str((params.get("FurnaceName", {}) or {}).get("value") or "Brennofen")
        # FurnaceName ist ab Werk "Nabertherm" -> kein doppeltes Praefix
        if not name.lower().startswith("nabertherm"):
            name = f"Nabertherm {name}"
        return DeviceInfo(
            identifiers={(DOMAIN, self._guid)},
            name=name.strip(),
            manufacturer="Nabertherm",
            model=snap.get("identification") or "Serie 500",
            sw_version=str(snap.get("softwareVersion") or ""),
            serial_number=str(snap.get("serialNumber") or ""),
        )

    @property
    def native_value(self):
        value = self._param_value()
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @property
    def available(self) -> bool:
        # Veralteter Snapshot (Controller laedt nicht mehr hoch) -> Messwerte nicht verfuegbar
        params = self._snapshot().get("parameters", {}) or {}
        return (
            super().available
            and self.entity_description.key in params
            and not self.coordinator.is_stale(self._guid)
        )


class NaberthermTimestampSensor(NaberthermSensor):
    """Zeitpunkt des Snapshots (Top-Level timeStamp statt parameters.<key>).

    Bleibt auch bei veraltetem Snapshot verfuegbar: er zeigt, seit wann Daten fehlen.
    """

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.snapshot_time(self._guid)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and self.native_value is not None
