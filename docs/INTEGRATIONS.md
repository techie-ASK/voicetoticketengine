# Integrations

**Local mock** is available by default and returns a persistent `MOCK-…` reference. **Export JSON** saves the edited ticket with nulls for unknown fields. Both work without an integration account. The browser displays the actual outbound JSON and destination before enabling the confirmation action.

To enable an external adapter on a private sandbox, copy [the examples](../examples/integrations.json) to a local file, remove unused entries, and substitute the supported tenant URL and instance configuration. Set `VTT_INTEGRATIONS_FILE` to its path, `VTT_ALLOWED_HOSTS` to a comma-separated set of exact hostnames, and `VTT_EXTERNAL_ENABLED=true`. Export each `VTT_CREDENTIAL_…` variable in the backend process. Restart to load configuration. Credentials do not belong in the integration JSON or browser.

| Adapter | Request | Reference | Configuration |
| --- | --- | --- | --- |
| ServiceNow | `POST /api/now/table/{table}` | `result.number` | Instance origin, table, and least-privilege REST account |
| Jira Cloud | `POST /rest/api/3/issue` | `key` | Instance origin, project key, issue type ID, and scoped account/token |
| Generic REST | `POST` to your configured path | Configurable dotted JSON path | HTTPS URL and API contract |

ServiceNow uses `short_description` and `description` by default. Use the Jira create metadata and ServiceNow table dictionary for writable instance-specific fields. Jira descriptions and the standard environment field use Atlassian Document Format. Optional field maps send scalar strings, so instance fields requiring arrays, objects, internal references, or complex values require an adapter extension. Generic REST sends nonnull canonical fields unless you supply a field map. It includes an `Idempotency-Key` header that the receiving API may honor. [ServiceNow Table API](https://www.servicenow.com/docs/r/api-reference/rest-apis/c_TableAPI.html) · [Jira Cloud issue API](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-post)

A draft and destination pair permits one successful or potentially successful attempt. If you confirm an identical payload again, the app shows the existing result. If you confirm a revised payload, the app reports a conflict and tells you the changes were unsent. For rejections caused by credentials, missing fields, or rate limits, correct the problem, then review and confirm again. A timeout, lost connection, unexpected response, or interruption yields **Uncertain**. Check the receiving system before taking further action. If the draft expires automatically, its unresolved receipt remains in **Draft history** with the destination, attempt ID, and last status timestamp. Select **Mark reconciled** after checking the destination to remove that receipt. Manually deleting a draft also deletes its attached submission history.

Connections require HTTPS on port 443 and public IPv4 resolution on an exact configured hostname. The connection uses the checked IP and verifies the tenant hostname through TLS. Redirects and HTTP proxies are disabled. Host allowlists should contain only dedicated ticketing tenants.
