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
