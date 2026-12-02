import ssl
from http import HTTPStatus
from typing import Any

from elastic_transport import HttpHeaders, NodeConfig, Urllib3HttpNode
from elastic_transport.client_utils import DEFAULT, DefaultType
from elasticsearch import Elasticsearch
from typing_extensions import override

from esctl.config import Context

# Media types elasticsearch-py 8 sends: `application/vnd.elasticsearch+json; compatible-with=8`
COMPATIBILITY_MEDIA_TYPE = "application/vnd.elasticsearch+json"


class ClientNotConfiguredError(RuntimeError):
    pass


class OpenSearchCompatibleNode(Urllib3HttpNode):
    """An HTTP node that lets elasticsearch-py talk to OpenSearch too. Responses of Elasticsearch go through untouched.

    elasticsearch-py only talks to Elasticsearch:
    - it refuses 2XX responses without the `X-Elastic-Product: Elasticsearch` header, which OpenSearch doesn't send;
    - it sends `compatible-with=8` media types, which OpenSearch refuses on requests with a body (406 Not Acceptable).

    The node recognizes OpenSearch by the missing header, on a 2XX or on this 406. From then on, it sends plain JSON media types,
    retries the refused request, and adds the header to its successful responses.
    """

    def __init__(self, config: NodeConfig) -> None:
        super().__init__(config)
        self.is_opensearch = False

    @staticmethod
    def _is_from_opensearch(status: int, headers: HttpHeaders) -> bool:
        # Elasticsearch puts the header on every response: the ones elasticsearch-py checks (2XX), and its errors
        is_success = HTTPStatus.OK <= status < HTTPStatus.MULTIPLE_CHOICES
        return "x-elastic-product" not in headers and (is_success or status == HTTPStatus.NOT_ACCEPTABLE)

    @staticmethod
    def _plain_json(headers: HttpHeaders | None) -> HttpHeaders | None:
        if headers is None:
            return None
        plain = HttpHeaders(headers)
        for name in ("accept", "content-type"):
            if (plain.get(name) or "").startswith(COMPATIBILITY_MEDIA_TYPE):
                plain[name] = "application/json"
        return plain

    @override
    def perform_request(
        self,
        method: str,
        target: str,
        body: bytes | None = None,
        headers: HttpHeaders | None = None,
        request_timeout: DefaultType | float | None = DEFAULT,
    ) -> Any:  # elastic-transport's NodeApiResponse is private
        if self.is_opensearch:
            headers = self._plain_json(headers)

        response = super().perform_request(method, target, body=body, headers=headers, request_timeout=request_timeout)

        if not self.is_opensearch and self._is_from_opensearch(response.meta.status, response.meta.headers):
            self.is_opensearch = True
            if response.meta.status == HTTPStatus.NOT_ACCEPTABLE:
                # Refused before being processed: safe to send again
                headers = self._plain_json(headers)
                response = super().perform_request(
                    method, target, body=body, headers=headers, request_timeout=request_timeout
                )

        # Only on successes, the responses the client checks: errors keep telling which product answered
        is_success = HTTPStatus.OK <= response.meta.status < HTTPStatus.MULTIPLE_CHOICES
        if self.is_opensearch and is_success and "x-elastic-product" not in response.meta.headers:
            response.meta.headers["X-Elastic-Product"] = "Elasticsearch"

        return response


class Client:
    """Process-wide holder of the Elasticsearch client.

    The application configures it once the configuration file and the context
    are loaded. Commands and settings helpers must fetch it lazily through
    `Client.get()` instead of at import time, because modules can be imported
    before the application is initialized.
    """

    _es: Elasticsearch | None = None

    @classmethod
    def configure(
        cls,
        context: Context,
        http_auth: tuple[str, str] | None = None,
    ) -> Elasticsearch:
        cls._es = cls.initialize_elasticsearch_connection(context, http_auth)
        return cls._es

    @classmethod
    def get(cls) -> Elasticsearch:
        if cls._es is None:
            msg = "The Elasticsearch client was used before the application configured it"
            raise ClientNotConfiguredError(msg)
        return cls._es

    @classmethod
    def reset(cls) -> None:
        cls._es = None

    @staticmethod
    def initialize_elasticsearch_connection(
        context: Context,
        http_auth: tuple[str, str] | None = None,
    ) -> Elasticsearch:
        elasticsearch_client_kwargs: dict[str, Any] = {
            "basic_auth": http_auth,
        }

        if context.settings.no_check_certificate:
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
            elasticsearch_client_kwargs["ssl_context"] = ssl_context
            elasticsearch_client_kwargs["verify_certs"] = False
            # Verification was explicitly disabled: don't warn on every request
            elasticsearch_client_kwargs["ssl_show_warn"] = False

        if context.settings.max_retries is not None:
            elasticsearch_client_kwargs["max_retries"] = context.settings.max_retries

        if context.settings.timeout is not None:
            elasticsearch_client_kwargs["request_timeout"] = context.settings.timeout

        return Elasticsearch(
            # The client spreads requests over every node and retries on another one when a node fails
            context.cluster.servers,
            node_class=OpenSearchCompatibleNode,
            **elasticsearch_client_kwargs,
        )
