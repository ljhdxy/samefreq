"""配置读取。

设计原则：所有字段都有空值默认，缺配置不允许导致启动失败。
理由：这个项目的核心体验是"没配 key 也能用"，配置缺失属于常态而不是异常。
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # 环境变量名大小写不敏感，JAMENDO_CLIENT_ID 映射到 jamendo_client_id
        case_sensitive=False,
    )

    jamendo_client_id: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    # 思考模式开关，只对支持该参数的厂商（如 DeepSeek）有意义：
    #   disabled = 关闭思考链，token 最省（默认）
    #   default  = 不发送该字段，交给厂商自己的默认值
    # 换成不认这个参数的厂商时，设成 default 即可，避免 400。
    llm_thinking: str = "disabled"
    port: int = 8000

    @property
    def jamendo_ready(self) -> bool:
        return bool(self.jamendo_client_id.strip())

    @property
    def llm_ready(self) -> bool:
        return bool(self.llm_api_key.strip())


settings = Settings()
