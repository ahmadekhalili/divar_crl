from datetime import datetime, timezone
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_serializer, field_validator


class GeneralItem(BaseModel):
    uid: str
    phone: Optional[int] = None
    agency: Optional[str] = ""
    mahale: Optional[str] = ""
    is_personal: Optional[bool] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None

    @field_validator("phone")
    @classmethod
    def phone_must_be_positive(cls, value):
        if value is not None and value < 0:
            raise ValueError("Phone number must be positive")
        return value

    @field_serializer("created_at")
    def serialize_datetime(self, value: datetime) -> str:
        return value.isoformat()


class ApartmentItem(GeneralItem):
    is_ejare: bool
    title: str = Field("", max_length=255)
    metraj: Optional[str] = Field("", max_length=50)
    age: Optional[str] = Field("", max_length=50)
    otagh: Optional[str] = Field("", max_length=50)
    total_price: Optional[str] = Field("", max_length=100)
    price_per_meter: Optional[str] = Field("", max_length=100)
    floor_number: Optional[str] = Field("", max_length=50)
    general_features: List[str] = Field(default_factory=list)
    description: Optional[str] = ""
    tags: List[str] = Field(default_factory=list)
    rough_time: str = Field("", max_length=255)
    rough_address: str = Field("", max_length=255)
    vadie: Optional[str] = ""
    ejare: Optional[str] = ""
    vadie_exchange: Optional[str] = ""
    image_srcs: List[str] = Field(default_factory=list)
    image_paths: List[str] = Field(default_factory=list)
    map_paths: List[str] = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)
    specs: Dict[str, str] = Field(default_factory=dict)
    features: List[str] = Field(default_factory=list)
    url: str
    expired: bool = False


class ZaminKolangyItem(GeneralItem):
    is_ejare: bool
    title: str = Field("", max_length=255)
    metraj: Optional[str] = Field("", max_length=50)
    total_price: Optional[str] = Field("", max_length=100)
    price_per_meter: Optional[str] = Field("", max_length=100)
    description: Optional[str] = ""
    tags: List[str] = Field(default_factory=list)
    rough_time: str = Field("", max_length=255)
    rough_address: str = Field("", max_length=255)
    vadie: Optional[str] = ""
    ejare: Optional[str] = ""
    vadie_exchange: Optional[str] = ""
    image_srcs: List[str] = Field(default_factory=list)
    image_paths: List[str] = Field(default_factory=list)
    map_paths: List[str] = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)
    url: str
    expired: bool = False


class VilaItem(GeneralItem):
    is_ejare: bool
    title: str = Field("", max_length=255)
    metraj: Optional[str] = Field("", max_length=50)
    age: Optional[str] = Field("", max_length=50)
    otagh: Optional[str] = Field("", max_length=50)
    total_price: Optional[str] = Field("", max_length=100)
    price_per_meter: Optional[str] = Field("", max_length=100)
    general_features: List[str] = Field(default_factory=list)
    description: Optional[str] = ""
    tags: List[str] = Field(default_factory=list)
    rough_time: str = Field("", max_length=255)
    rough_address: str = Field("", max_length=255)
    vadie: Optional[str] = ""
    ejare: Optional[str] = ""
    vadie_exchange: Optional[str] = ""
    image_srcs: List[str] = Field(default_factory=list)
    image_paths: List[str] = Field(default_factory=list)
    map_paths: List[str] = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)
    specs: Dict[str, str] = Field(default_factory=dict)
    features: List[str] = Field(default_factory=list)
    url: str
    zamin_metraj: Optional[str] = ""
    expired: bool = False
