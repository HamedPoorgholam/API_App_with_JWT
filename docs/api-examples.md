# API Examples

Base URL (local): `http://localhost:8000`

## Health Check

```bash
curl -s http://localhost:8000/health/
```

Response:

```json
{"status":"ok","service":"enterprise-integration-api"}
```

## Authentication

### Admin JWT (existing, preserved)

```bash
curl -X POST http://localhost:8000/api/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "your-password"}'
```

Use returned `access` token for admin endpoints:

```http
Authorization: Bearer <access_token>
```

### Partner API Key (event ingestion)

Use the plaintext API key returned when creating/rotating a partner:

```http
X-API-Key: eia_<prefix>_<secret>
```

## Partner Management (Admin)

### Create partner

```bash
curl -X POST http://localhost:8000/api/v1/partners/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "CRM",
    "slug": "crm",
    "webhook_url": "https://crm.example.com/webhooks/inbound",
    "is_active": true
  }'
```

Response includes one-time credentials:

```json
{
  "partner": {"id": "...", "name": "CRM", "slug": "crm", "webhook_url": "...", "api_key_prefix": "...", "is_active": true, "created_at": "...", "updated_at": "..."},
  "api_key": "eia_...",
  "webhook_secret": "..."
}
```

## Event Ingestion (Partner API key)

`POST /api/v1/events` requires:
- `X-API-Key` header (source partner)
- `Idempotency-Key` header (unique per source partner)

```bash
curl -X POST http://localhost:8000/api/v1/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <partner_api_key>" \
  -H "Idempotency-Key: order-1250-created" \
  -d '{
    "event_type": "order.created",
    "payload": {
      "order_id": 1250,
      "customer_name": "Ali",
      "total_price": 2500000
    }
  }'
```

Success (new event): `202 Accepted`

```json
{
  "id": "...",
  "source_partner": "crm",
  "event_type": "order.created",
  "payload": {"order_id": 1250, "customer_name": "Ali", "total_price": 2500000},
  "idempotency_key": "order-1250-created",
  "payload_hash": "...",
  "created_at": "...",
  "deliveries_created": 1,
  "replayed": false
}
```

Replay with same key + same payload: `200 OK` with `"replayed": true`.
Replay with same key + different payload: `409 Conflict`.

## Monitoring / Query APIs (Admin JWT required)

All query endpoints require an admin JWT (`Authorization: Bearer <access_token>`). Responses are paginated (`?page=N`, 20 items per page).

### List events

Supports `event_type`, `source_partner` (slug), `created_after`, `created_before`, `ordering` (`created_at`, `-created_at`, `event_type`, `-event_type`).

```bash
curl -H "Authorization: Bearer <access_token>" \
  "http://localhost:8000/api/v1/events/?event_type=order.created&source_partner=crm&ordering=-created_at"
```

### Event detail (includes deliveries)

```bash
curl -H "Authorization: Bearer <access_token>" \
  http://localhost:8000/api/v1/events/<event_uuid>/
```

### List deliveries

Supports `status` (`pending`, `processing`, `delivered`, `retrying`, `failed`), `destination_partner` (slug), `event_type`, `event` (UUID), `last_http_status`, `has_error` (`true`/`false`), `created_after`, `created_before`, `ordering`.

```bash
curl -H "Authorization: Bearer <access_token>" \
  "http://localhost:8000/api/v1/deliveries/?status=failed&has_error=true"
```

### Delivery detail (includes nested event)

```bash
curl -H "Authorization: Bearer <access_token>" \
  http://localhost:8000/api/v1/deliveries/<delivery_uuid>/
```

### Delivery status summary

```bash
curl -H "Authorization: Bearer <access_token>" \
  http://localhost:8000/api/v1/deliveries/summary/
```

Response:

```json
{
  "total": 12,
  "by_status": {"pending": 0, "processing": 0, "delivered": 9, "retrying": 1, "failed": 2},
  "due_for_retry": 1,
  "avg_attempt_count": 1.25,
  "last_delivery_at": "2026-12-22T12:00:00Z"
}
```

### Manual retry of a failed delivery

```bash
curl -X POST -H "Authorization: Bearer <access_token>" \
  http://localhost:8000/api/v1/deliveries/<delivery_uuid>/retry/
```

Returns `202 Accepted` with delivery status, `409 Conflict` if the delivery is not failed, `404 Not Found` if unknown.
