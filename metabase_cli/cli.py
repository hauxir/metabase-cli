import json
import os
from typing import Any

import click
from rich.console import Console
from rich.table import Table

from metabase_cli import config
from metabase_cli.client import MetabaseClient

console = Console()


def get_client() -> MetabaseClient:
    base_url = os.environ.get("METABASE_URL") or config.get_url()
    if not base_url:
        console.print("[red]Error: No Metabase URL configured. Run 'metabase login' first.[/red]")
        raise SystemExit(1)
    token = os.environ.get("METABASE_TOKEN") or config.get_token()
    return MetabaseClient(base_url, token)


@click.group()
def main() -> None:
    """Metabase CLI - Manage your Metabase from the command line."""


# === Authentication ===


@main.command()
@click.option("--url", "-s", help="Metabase server URL")
@click.option("--username", "-u", help="Email or username")
@click.option("--password", "-p", help="Password", hide_input=True)
def login(url: str | None, username: str | None, password: str | None) -> None:
    """Login and save credentials."""
    if not url:
        current_url = config.get_url()
        if current_url:
            url = click.prompt("Metabase URL", default=current_url)
        else:
            url = click.prompt("Metabase URL (e.g. https://metabase.example.com)")
    config.set_url(url)

    if not username:
        username = click.prompt("Username/Email")
    if not password:
        password = click.prompt("Password", hide_input=True)

    client = MetabaseClient(url)
    token = client.login(username, password)
    client.close()

    config.set_token(token)
    console.print("[green]Login successful![/green]")
    console.print(f"Config saved to {config.CONFIG_FILE}")


@main.command()
def logout() -> None:
    """Clear saved credentials."""
    config.clear_config()
    console.print("[green]Logged out - credentials cleared[/green]")


@main.command("config-show")
def config_show() -> None:
    """Show current configuration."""
    console.print(f"[bold]Config file:[/bold] {config.CONFIG_FILE}")
    url = config.get_url()
    console.print(f"[bold]URL:[/bold] {url or '[dim]not set[/dim]'}")
    token = config.get_token()
    if token:
        console.print(f"[bold]Token:[/bold] {token[:20]}...")
    else:
        console.print("[bold]Token:[/bold] [dim]not set[/dim]")


@main.command("whoami")
def whoami() -> None:
    """Show current user info."""
    with get_client() as client:
        user = client.get_current_user()
        console.print(f"[bold]Email:[/bold] {user.get('email')}")
        console.print(f"[bold]Name:[/bold] {user.get('first_name')} {user.get('last_name')}")
        console.print(f"[bold]ID:[/bold] {user.get('id')}")
        console.print(f"[bold]Superuser:[/bold] {user.get('is_superuser')}")


# === Databases ===


@main.command()
def databases() -> None:
    """List all databases."""
    with get_client() as client:
        dbs = client.get_databases()
        table = Table(title="Databases")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="green")
        table.add_column("Engine", style="dim")
        for db in dbs:
            table.add_row(str(db.get("id")), str(db.get("name")), str(db.get("engine")))
        console.print(table)


@main.command("database")
@click.argument("database_id", type=int)
def database_show(database_id: int) -> None:
    """Show database details and tables."""
    with get_client() as client:
        db = client.get_database(database_id)
        console.print(f"[bold cyan]Database: {db.get('name')}[/bold cyan]")
        console.print(f"ID: {db.get('id')}")
        console.print(f"Engine: {db.get('engine')}")

        tables = client.get_database_tables(database_id)
        if tables:
            table = Table(title="Tables")
            table.add_column("ID", style="cyan")
            table.add_column("Name", style="green")
            table.add_column("Schema", style="dim")
            for t in tables:
                table.add_row(str(t.get("id")), str(t.get("name")), str(t.get("schema") or ""))
            console.print(table)


# === Maps ===


@main.command()
def maps() -> None:
    """List available map regions."""
    with get_client() as client:
        settings = client._get("/api/setting")
        assert isinstance(settings, list)
        geojson = next((s for s in settings if s.get("key") == "custom-geojson"), None)
        if geojson and geojson.get("value"):
            table = Table(title="Available Map Regions")
            table.add_column("Region ID", style="cyan")
            table.add_column("Name", style="green")
            table.add_column("Built-in", style="dim")
            for region_id, region_data in geojson["value"].items():
                table.add_row(
                    region_id,
                    str(region_data.get("name")),
                    "Yes" if region_data.get("builtin") else "",
                )
            console.print(table)
        else:
            console.print("[dim]No map regions found[/dim]")


# === Dashboards ===


@main.command()
def dashboards() -> None:
    """List all dashboards."""
    with get_client() as client:
        dashes = client.get_dashboards()
        table = Table(title="Dashboards")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="green")
        for dash in dashes:
            table.add_row(str(dash.get("id")), str(dash.get("name")))
        console.print(table)


@main.command("dashboard")
@click.argument("dashboard_id", type=int)
def dashboard_show(dashboard_id: int) -> None:
    """Show dashboard details."""
    with get_client() as client:
        dash = client.get_dashboard(dashboard_id)
        console.print(f"[bold cyan]Dashboard: {dash.get('name')}[/bold cyan]")
        console.print(f"ID: {dash.get('id')}")
        if dash.get("description"):
            console.print(f"Description: {dash.get('description')}")

        cards = dash.get("dashcards", [])
        if cards:
            table = Table(title="Cards")
            table.add_column("Card ID", style="cyan")
            table.add_column("Name", style="green")
            for card in cards:
                card_data = card.get("card", {})
                if card_data:
                    table.add_row(str(card_data.get("id")), str(card_data.get("name")))
            console.print(table)


@main.command("dashboard-create")
@click.argument("name")
@click.option("--collection-id", "-c", type=int, help="Collection ID")
def dashboard_create(name: str, collection_id: int | None) -> None:
    """Create a new dashboard."""
    with get_client() as client:
        dash = client.create_dashboard(name, collection_id)
        console.print(f"[green]Created dashboard:[/green] {dash.get('name')} (ID: {dash.get('id')})")


@main.command("dashboard-delete")
@click.argument("dashboard_id", type=int)
@click.confirmation_option(prompt="Are you sure you want to delete this dashboard?")
def dashboard_delete(dashboard_id: int) -> None:
    """Delete a dashboard."""
    with get_client() as client:
        client.delete_dashboard(dashboard_id)
        console.print("[green]Dashboard deleted[/green]")


@main.command("dashboard-add-card")
@click.argument("dashboard_id", type=int)
@click.argument("card_id", type=int)
@click.option("--row", "-r", type=int, default=0, help="Row position (default: auto)")
@click.option("--col", "-c", type=int, default=0, help="Column position (default: auto)")
@click.option("--width", "-w", type=int, default=4, help="Card width (default: 4)")
@click.option("--height", "-h", type=int, default=4, help="Card height (default: 4)")
def dashboard_add_card(
    dashboard_id: int, card_id: int, row: int, col: int, width: int, height: int
) -> None:
    """Add a card to a dashboard."""
    with get_client() as client:
        client.add_card_to_dashboard(dashboard_id, card_id, row, col, width, height)
        card = client.get_card(card_id)
        console.print(f"[green]Added card '{card.get('name')}' to dashboard {dashboard_id}[/green]")


# === Cards (Saved Questions) ===


@main.command()
@click.option("--limit", "-l", default=50, help="Number of cards to show")
def cards(limit: int) -> None:
    """List saved questions (cards)."""
    with get_client() as client:
        card_list = client.get_cards()
        table = Table(title="Saved Questions")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="green")
        table.add_column("Display", style="dim")
        table.add_column("Database", style="dim")
        for card in card_list[:limit]:
            table.add_row(
                str(card.get("id")),
                str(card.get("name")),
                str(card.get("display")),
                str(card.get("database_id")),
            )
        console.print(table)
        if len(card_list) > limit:
            console.print(f"[dim]Showing {limit} of {len(card_list)} cards[/dim]")


@main.command("card")
@click.argument("card_id", type=int)
def card_show(card_id: int) -> None:
    """Show card (saved question) details."""
    with get_client() as client:
        card = client.get_card(card_id)
        console.print(f"[bold cyan]Card: {card.get('name')}[/bold cyan]")
        console.print(f"ID: {card.get('id')}")
        console.print(f"Display: {card.get('display')}")
        console.print(f"Database ID: {card.get('database_id')}")
        if card.get("description"):
            console.print(f"Description: {card.get('description')}")

        dataset_query = card.get("dataset_query", {})
        if dataset_query.get("type") == "native":
            query = dataset_query.get("native", {}).get("query", "")
            console.print("\n[bold]Query:[/bold]")
            console.print(query)


@main.command("card-create")
@click.argument("name")
@click.option("--database-id", "-d", type=int, required=True, help="Database ID")
@click.option("--query", "-q", required=True, help="SQL query")
@click.option("--display", default="table", help="Display type (table, bar, line, pie, sankey, etc.)")
@click.option("--collection-id", "-c", type=int, help="Collection ID")
def card_create(name: str, database_id: int, query: str, display: str, collection_id: int | None) -> None:
    """Create a new saved question (card)."""
    with get_client() as client:
        card = client.create_card(name, database_id, query, display, collection_id)
        console.print(f"[green]Created card:[/green] {card.get('name')} (ID: {card.get('id')})")
        url = config.get_url()
        if url:
            console.print(f"[dim]View at: {url}/question/{card.get('id')}[/dim]")


@main.command("card-update")
@click.argument("card_id", type=int)
@click.option("--name", "-n", help="New name")
@click.option("--query", "-q", help="New SQL query")
@click.option("--display", help="New display type")
@click.option("--map-region", help="Map region (world_countries, us_states, or custom)")
def card_update(
    card_id: int, name: str | None, query: str | None, display: str | None, map_region: str | None
) -> None:
    """Update a saved question (card)."""
    with get_client() as client:
        kwargs: dict[str, Any] = {}
        current: dict[str, Any] | None = None
        if name:
            kwargs["name"] = name
        if display:
            kwargs["display"] = display
        if query:
            # Need to get current card to preserve database_id
            current = client.get_card(card_id)
            db_id = current.get("database_id")
            kwargs["dataset_query"] = {
                "type": "native",
                "database": db_id,
                "native": {"query": query},
            }
        if map_region:
            if current is None:
                current = client.get_card(card_id)
            viz_settings = current.get("visualization_settings", {})
            viz_settings["map.type"] = "region"
            viz_settings["map.region"] = map_region
            kwargs["visualization_settings"] = viz_settings
        if not kwargs:
            console.print("[yellow]No updates provided[/yellow]")
            return
        card = client.update_card(card_id, **kwargs)
        console.print(f"[green]Updated card:[/green] {card.get('name')}")


@main.command("card-delete")
@click.argument("card_id", type=int)
@click.confirmation_option(prompt="Are you sure you want to delete this card?")
def card_delete(card_id: int) -> None:
    """Delete a saved question (card)."""
    with get_client() as client:
        client.delete_card(card_id)
        console.print("[green]Card deleted[/green]")


@main.command("card-run")
@click.argument("card_id", type=int)
@click.option("--format", "-f", "output_format", default="table", type=click.Choice(["table", "json", "csv"]))
@click.option("--limit", "-l", default=100, help="Number of rows to show")
def card_run(card_id: int, output_format: str, limit: int) -> None:
    """Run a saved question and show results."""
    with get_client() as client:
        result = client.run_card_query(card_id)
        _display_query_result(result, output_format, limit)


# === Ad-hoc Queries ===


@main.command("query")
@click.argument("database_id", type=int)
@click.argument("sql")
@click.option("--format", "-f", "output_format", default="table", type=click.Choice(["table", "json", "csv"]))
@click.option("--limit", "-l", default=100, help="Number of rows to show")
def run_query(database_id: int, sql: str, output_format: str, limit: int) -> None:
    """Run an ad-hoc SQL query."""
    with get_client() as client:
        result = client.run_query(database_id, sql)
        _display_query_result(result, output_format, limit)


def _display_query_result(result: dict[str, Any], output_format: str, limit: int) -> None:
    """Display query results in the specified format."""
    data = result.get("data", {})
    rows = data.get("rows", [])
    cols = data.get("cols", [])
    col_names = [c.get("display_name") or c.get("name") for c in cols]

    if output_format == "json":
        output = []
        for row in rows[:limit]:
            output.append(dict(zip(col_names, row)))
        console.print(json.dumps(output, indent=2, default=str))
    elif output_format == "csv":
        console.print(",".join(col_names))
        for row in rows[:limit]:
            console.print(",".join(str(v) for v in row))
    else:  # table
        table = Table()
        for col_name in col_names:
            table.add_column(str(col_name))
        for row in rows[:limit]:
            table.add_row(*[str(v) if v is not None else "" for v in row])
        console.print(table)

    if len(rows) > limit:
        console.print(f"[dim]Showing {limit} of {len(rows)} rows[/dim]")

    running_time = result.get("running_time")
    if running_time:
        console.print(f"[dim]Query time: {running_time}ms[/dim]")


# === Collections ===


@main.command()
def collections() -> None:
    """List all collections."""
    with get_client() as client:
        colls = client.get_collections()
        table = Table(title="Collections")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="green")
        table.add_column("Personal", style="dim")
        for coll in colls:
            table.add_row(
                str(coll.get("id")),
                str(coll.get("name")),
                "Yes" if coll.get("personal_owner_id") else "",
            )
        console.print(table)


@main.command("collection")
@click.argument("collection_id")
def collection_show(collection_id: str) -> None:
    """Show collection contents."""
    with get_client() as client:
        items = client.get_collection_items(collection_id)
        table = Table(title=f"Collection {collection_id} Items")
        table.add_column("Type", style="cyan")
        table.add_column("ID", style="dim")
        table.add_column("Name", style="green")
        for item in items:
            table.add_row(str(item.get("model")), str(item.get("id")), str(item.get("name")))
        console.print(table)


@main.command("collection-create")
@click.argument("name")
@click.option("--parent-id", "-p", type=int, help="Parent collection ID")
def collection_create(name: str, parent_id: int | None) -> None:
    """Create a new collection."""
    with get_client() as client:
        coll = client.create_collection(name, parent_id)
        console.print(f"[green]Created collection:[/green] {coll.get('name')} (ID: {coll.get('id')})")


# === Search ===


@main.command()
@click.argument("query")
@click.option("--type", "-t", "model_type", help="Filter by type (card, dashboard, collection, table)")
def search(query: str, model_type: str | None) -> None:
    """Search for cards, dashboards, and collections."""
    with get_client() as client:
        models = [model_type] if model_type else None
        results = client.search(query, models)
        table = Table(title=f"Search Results for '{query}'")
        table.add_column("Type", style="cyan")
        table.add_column("ID", style="dim")
        table.add_column("Name", style="green")
        for item in results:
            table.add_row(str(item.get("model")), str(item.get("id")), str(item.get("name")))
        console.print(table)
        if not results:
            console.print("[dim]No results found[/dim]")


if __name__ == "__main__":
    main()
