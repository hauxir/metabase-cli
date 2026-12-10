# metabase-cli

A command-line interface for [Metabase](https://www.metabase.com/) - query your data, manage dashboards, and create visualizations from the terminal.

## Installation

```bash
pip install git+https://github.com/hauxir/metabase-cli.git
```

Or clone and install locally:

```bash
git clone https://github.com/hauxir/metabase-cli.git
cd metabase-cli
pip install -e .
```

## Quick Start

```bash
# Login to your Metabase instance
metabase login

# List databases
metabase databases

# Run a query
metabase query 1 "SELECT * FROM users LIMIT 10"

# List saved questions
metabase cards
```

## Commands

### Authentication

| Command | Description |
|---------|-------------|
| `metabase login` | Login and save credentials |
| `metabase logout` | Clear saved credentials |
| `metabase whoami` | Show current user info |
| `metabase config-show` | Show current configuration |

### Databases

| Command | Description |
|---------|-------------|
| `metabase databases` | List all databases |
| `metabase database <id>` | Show database details and tables |

### Queries

| Command | Description |
|---------|-------------|
| `metabase query <db_id> "<sql>"` | Run an ad-hoc SQL query |
| `metabase card-run <card_id>` | Run a saved question |

Query output formats: `--format table` (default), `--format json`, `--format csv`

### Saved Questions (Cards)

| Command | Description |
|---------|-------------|
| `metabase cards` | List all saved questions |
| `metabase card <id>` | Show card details and query |
| `metabase card-create <name> -d <db_id> -q "<sql>"` | Create a new card |
| `metabase card-update <id>` | Update a card |
| `metabase card-delete <id>` | Delete a card |

### Dashboards

| Command | Description |
|---------|-------------|
| `metabase dashboards` | List all dashboards |
| `metabase dashboard <id>` | Show dashboard details |
| `metabase dashboard-create <name>` | Create a new dashboard |
| `metabase dashboard-delete <id>` | Delete a dashboard |

### Collections

| Command | Description |
|---------|-------------|
| `metabase collections` | List all collections |
| `metabase collection <id>` | Show collection contents |
| `metabase collection-create <name>` | Create a new collection |

### Search

| Command | Description |
|---------|-------------|
| `metabase search <query>` | Search cards, dashboards, and collections |

## Examples

### Run a query and get JSON output

```bash
metabase query 1 "SELECT name, email FROM users WHERE created_at > '2024-01-01'" --format json
```

### Create a line chart

```bash
metabase card-create "Weekly Signups" \
  --database-id 1 \
  --query "SELECT date_trunc('week', created_at) as week, COUNT(*) FROM users GROUP BY 1" \
  --display line
```

### Create a Sankey diagram

```bash
metabase card-create "User Flow" \
  --database-id 1 \
  --query "SELECT source, target, count FROM user_flow" \
  --display sankey
```

### Update a card's query

```bash
metabase card-update 42 --query "SELECT * FROM events WHERE time >= now() - interval '7 days'"
```

## Environment Variables

You can also configure the CLI using environment variables:

- `METABASE_URL` - Metabase server URL
- `METABASE_TOKEN` - Session token (alternative to login)
- `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET` - Cloudflare Access [service token](https://developers.cloudflare.com/cloudflare-one/identity/service-tokens/), for machines without a browser. Sent as headers with every request. Set both or neither.

If the server is behind [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/applications/non-http/cloudflared-authentication/) and no service token is set, the CLI signs you in with [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) (`brew install cloudflared`): the first request opens your browser to log in, and the token is reused until it expires.

## Configuration

Credentials are stored in `~/.config/metabase/config.json` with restricted permissions (600).

## Display Types

Supported display types for cards:
- `table` - Data table
- `bar` - Bar chart
- `line` - Line chart
- `area` - Area chart
- `pie` - Pie chart
- `sankey` - Sankey diagram (Metabase 52+)
- `funnel` - Funnel chart
- `scalar` - Single number
- `progress` - Progress bar
- `gauge` - Gauge chart
- `map` - Map visualization
- `pivot` - Pivot table

## License

MIT
