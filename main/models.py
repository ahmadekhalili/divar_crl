from django.db import models

from pydantic import BaseModel, AnyHttpUrl, Field, validator, field_serializer
from typing import List, Dict, Optional

from datetime import datetime


# ─── all services (django & mongo) use this structure ___
class GeneralModel(BaseModel):     # adding attrs  to model, will auto add to mongo table (auto sync)
    uid: str   # id created for each file by divar
    phone: Optional[int] = Field(None, description="Phone number, None if unavailable")  # should defind here because of validator
    agency: Optional[str] = Field("")   # used in FileBase class
    mahale: Optional[str] = Field("")   # like kianshahr ,...
    is_personal: Optional[bool] = Field(None)  # published by personal or "amlaki", defult is None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = None

    @validator("phone")
    def phone_must_be_positive(cls, v):
        if v is not None and v < 0:
            raise ValueError("Phone number must be positive")
        return v

    @staticmethod
    async def index_creation(mongo_db):
        await mongo_db.apartment.create_index("uid")  # .create_index("uid", unique=True)
        await mongo_db.zamin_kolangy.create_index("uid")
        await mongo_db.vila.create_index("uid")

        await mongo_db.apartment.create_index("expired")
        await mongo_db.zamin_kolangy.create_index("expired")
        await mongo_db.vila.create_index("expired")

        await mongo_db.apartment.create_index("created")
        await mongo_db.zamin_kolangy.create_index("created")
        await mongo_db.vila.create_index("created")

    @staticmethod
    async def index_deletaion(mongo_db):  # for apply new indexes without error
        await mongo_db.apartment.drop_index("uid_1")  # .create_index("uid", unique=True)
        await mongo_db.zamin_kolangy.drop_index("uid_1")
        await mongo_db.vila.drop_index("uid_1")

        await mongo_db.apartment.drop_index("expired_1")
        await mongo_db.zamin_kolangy.drop_index("expired_1")
        await mongo_db.vila.drop_index("expired_1")

        await mongo_db.apartment.drop_index("created_1")
        await mongo_db.zamin_kolangy.drop_index("created_1")
        await mongo_db.vila.drop_index("created_1")

    @field_serializer('created_at')
    def serialize_datetime(self, value: datetime) -> str:  # should call .model_dump() to run this func
        """
        SERIALIZATION (OUTPUT): Convert datetime to string when outputting
        This runs when you call apartmentitem_obj.__dict__() or .model_dump()
        """
        # Format the datetime as a string in your preferred format
        # This will include the timezone info
        return value.strftime("%Y-%m-%d %H:%M:%S %Z")

class ApartmentItem(GeneralModel):
    # 'uid', 'is_ejare', 'url' are required fields
    is_ejare: bool
    title: str = Field("", max_length=255, description="Listing title")  # put ... instead of ... for required
    metraj: Optional[str] = Field("", max_length=50)  # if not provided value, set to blank str and dont raise error
    age: Optional[str] = Field("", max_length=50)
    otagh: Optional[str] = Field("", max_length=50)
    total_price: Optional[str] = Field("", max_length=100)

    price_per_meter: Optional[str] = Field("", max_length=100)
    floor_number: Optional[str] = Field("", max_length=50)
    general_features: List[str]   = Field(default_factory=list)
    description: Optional[str] = Field("")
    tags: List[str] = Field(default_factory=list)

    rough_time: str = Field("", max_length=255, description="time file posted to divar like: نیم ساعت پیش")
    rough_address: str = Field("", max_length=255)

    vadie: Optional[str] = Field("")  # just for ejare files, vadie_exchange means can ejare vadie can be exchange or not, it is str
    ejare: Optional[str] = Field("")
    vadie_exchange: Optional[str] = Field("")

    image_srcs: List[str]   = Field(default_factory=list)
    image_paths: List[str]   = Field(default_factory=list)  # used only in mongo (after upload), not in redis
    map_paths: List[str]   = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)

    specs: Dict[str, str] = Field(default_factory=dict)
    features: List[str]   = Field(default_factory=list)
    url: str

    expired: bool = False


class ZaminKolangyItem(GeneralModel):  # general_features, features, specs, age, otagh, floor_number removed for zamin kolangy
    is_ejare: bool
    title: str = Field("", max_length=255, description="Listing title")  # put ... instead of ... for required
    metraj: Optional[str] = Field("", max_length=50)  # if not provided value, set to blank str and dont raise error
    total_price: Optional[str] = Field("", max_length=100)

    price_per_meter: Optional[str] = Field("", max_length=100)
    description: Optional[str] = Field("")
    tags: List[str] = Field(default_factory=list)

    rough_time: str = Field("", max_length=255, description="time file posted to divar like: نیم ساعت پیش")
    rough_address: str = Field("", max_length=255)

    vadie: Optional[str] = Field("")
    ejare: Optional[str] = Field("")
    vadie_exchange: Optional[str] = Field("")

    image_srcs: List[str]   = Field(default_factory=list)
    image_paths: List[str]   = Field(default_factory=list)  # used only in mongo (after upload), not in redis
    map_paths: List[str]   = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)

    url: str

    expired: bool = False


class VilaItem(GeneralModel):  # floor_number removed for vila
    is_ejare: bool
    title: str = Field("", max_length=255, description="Listing title")  # put ... instead of ... for required
    metraj: Optional[str] = Field("", max_length=50)  # if not provided value, set to blank str and dont raise error
    age: Optional[str] = Field("", max_length=50)
    otagh: Optional[str] = Field("", max_length=50)
    total_price: Optional[str] = Field("", max_length=100)

    price_per_meter: Optional[str] = Field("", max_length=100)
    general_features: List[str]   = Field(default_factory=list)
    description: Optional[str] = Field("")
    tags: List[str] = Field(default_factory=list)

    rough_time: str = Field("", max_length=255, description="time file posted to divar like: نیم ساعت پیش")
    rough_address: str = Field("", max_length=255)

    vadie: Optional[str] = Field("")
    ejare: Optional[str] = Field("")
    vadie_exchange: Optional[str] = Field("")

    image_srcs: List[str]   = Field(default_factory=list)
    image_paths: List[str]   = Field(default_factory=list)  # used only in mongo (after upload), not in redis
    map_paths: List[str]   = Field(default_factory=list)
    map_tiles_urls: List[str] = Field(default_factory=list)
    map_tiles_buildings: Dict[str, List] = Field(default_factory=dict)

    specs: Dict[str, str] = Field(default_factory=dict)
    features: List[str]   = Field(default_factory=list)
    url: str

    zamin_metraj : Optional[str] = Field("")       # only for vali hoses

    expired: bool = False
