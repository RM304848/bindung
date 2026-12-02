"""Die Kommandozeile `bindung` (PLAN.md, Abschnitte 4 und 11)."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from zugang import StartupError

from bindung import db, export, konten, pfade

app = typer.Typer(help="Bindung: den Kontakt zu den Menschen halten, die einem wichtig sind.",
                  no_args_is_help=True)
nutzer_app = typer.Typer(help="Nutzer anlegen, Passwort setzen, auflisten.",
                         no_args_is_help=True)
app.add_typer(nutzer_app, name="nutzer")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", envvar="BINDUNG_HOST",
                             help="Adresse; Vorgabe: nur dieser Rechner"),
    port: int = typer.Option(8785, envvar="BINDUNG_PORT", help="Port"),
    reload: bool = typer.Option(False, "--reload",
                                help="Bei jeder Codeaenderung von selbst neu starten"),
) -> None:
    """Startet den Server (Vorgabe http://127.0.0.1:8785)."""
    import uvicorn

    try:
        z = konten.zugang()
        z.check_startup(host)
    except StartupError as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    if z.mode is None:
        typer.echo("Noch kein Anmeldemodus gewählt: Die Seite zeigt beim ersten Öffnen den "
                   "Startbildschirm (oder: bindung nutzer anlegen <name>).")
    paket = str(Path(__file__).resolve().parent)
    uvicorn.run("bindung.web.server:bauen", factory=True, host=host, port=port, reload=reload,
                reload_dirs=[paket] if reload else None)


@app.command("app")
def app_starten() -> None:
    """Startet Bindung wie die Mac-App: Server auf Port 8788, Menüleiste, Browser.

    Dasselbe tut der Doppelklick auf die App aus der .dmg.
    """
    from bindung import starter

    starter.main()


@app.command("mcp")
def mcp_starten(
    nutzer: str = typer.Option(None, "--nutzer", help="Als dieser Nutzer handeln; ohne Angabe "
                                                     "der einzige Nutzer"),
) -> None:
    """Spricht MCP über stdin/stdout: ein Bot fragt ab und trägt ein, als dieser Nutzer.

    Für Claude Desktop und andere MCP-Clients (docs/mcp.md). stdout gehört dem Protokoll;
    Meldungen stehen auf stderr.
    """
    from bindung import mcp
    from bindung.mcp import werkzeuge

    con = db.verbinden()
    try:
        werkzeuge.nutzer_waehlen(con, nutzer)
    except werkzeuge.Meldung as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    mcp.laufen(nutzer=nutzer)


@app.command()
def ort() -> None:
    """Zeigt den Datenordner und warum es dieser ist."""
    wurzel, grund = pfade.wurzel_mit_grund()
    typer.echo(f"Datenordner: {wurzel}")
    typer.echo(f"Grund:       {grund}")


def _verbindung():
    return db.verbinden()


@nutzer_app.command("anlegen")
def nutzer_anlegen(name: str = typer.Argument(..., help="Name des neuen Nutzers")) -> None:
    """Legt einen Nutzer an; das Passwort wird zweimal verdeckt abgefragt.

    Der erste Nutzer wählt damit „eigene Passwörter“ und ist auch Verwalter.
    """
    passwort = typer.prompt("Passwort", hide_input=True, confirmation_prompt=True)
    con = _verbindung()
    try:
        konten.anlegen(con, name, passwort)
    except konten.KontoFehler as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    typer.echo(f"Nutzer „{name.strip()}“ angelegt.")


@nutzer_app.command("passwort")
def nutzer_passwort(name: str = typer.Argument(..., help="Name des Nutzers")) -> None:
    """Setzt ein neues Passwort; alle Sitzungen des Nutzers enden."""
    passwort = typer.prompt("Neues Passwort", hide_input=True, confirmation_prompt=True)
    con = _verbindung()
    try:
        konten.setze_passwort(con, name, passwort)
    except konten.KontoFehler as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    typer.echo(f"Passwort von „{name.strip()}“ geändert.")


@nutzer_app.command("liste")
def nutzer_liste() -> None:
    """Zeigt alle Nutzer mit ihren Rollen."""
    con = _verbindung()
    try:
        nutzer = konten.liste(con)
        z = konten.zugang()
        rollen = {u.id: ", ".join(sorted(u.roles)) for u in z.users.list()}
    finally:
        con.close()
    if not nutzer:
        typer.echo("Noch kein Nutzer.")
    for zeile in nutzer:
        typer.echo(f"{zeile['name']}  ({rollen.get(zeile['zugang_id'], '-')}; "
                   f"seit {zeile['erstellt_am'][:10]})")


@nutzer_app.command("verknuepfen")
def nutzer_verknuepfen(name: str = typer.Argument(..., help="Name des Nutzers in Bindung"),
                       sub: str = typer.Argument(..., help="Pocket-ID-Kennung (sub)")) -> None:
    """Verknüpft einen Nutzer mit seinem Pocket-ID-Konto, vor dem ersten Pocket-ID-Login."""
    con = _verbindung()
    try:
        zeile = konten.finden(con, name)
        konten.zugang().users.link_external_id(zeile["zugang_id"], sub)
    except konten.KontoFehler as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    typer.echo(f"„{zeile['name']}“ ist mit dem Pocket-ID-Konto verknüpft.")


@nutzer_app.command("exportieren")
def nutzer_exportieren(name: str = typer.Argument(..., help="Name des Nutzers"),
                       nach: Path = typer.Option(..., "--nach", help="Zieldatei (.json)")) -> None:
    """Schreibt alle Daten dieses Nutzers in eine Datei."""
    con = _verbindung()
    try:
        zeile = konten.finden(con, name)
        inhalt = export.fuer_nutzer(con, zeile["id"])
    except konten.KontoFehler as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    nach.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2), encoding="utf-8")
    nach.chmod(0o600)
    typer.echo(f"Export von „{zeile['name']}“ geschrieben: {nach}")


@nutzer_app.command("entfernen")
def nutzer_entfernen(
    name: str = typer.Argument(..., help="Name des Nutzers"),
    export_datei: Path = typer.Option(None, "--export", help="Datei aus `nutzer exportieren`"),
) -> None:
    """Löscht einen Nutzer samt allen seinen Daten. Nicht rückgängig zu machen.

    Verlangt eine vorhandene Exportdatei und danach den Namen zur Bestätigung.
    """
    if export_datei is None or not export_datei.is_file():
        typer.echo("Erst exportieren (bindung nutzer exportieren <name> --nach datei.json), "
                   "dann mit --export datei.json noch einmal aufrufen. Ohne Export-Datei "
                   "wird nichts gelöscht.", err=True)
        raise typer.Exit(1)
    con = _verbindung()
    try:
        zeile = konten.finden(con, name)
        if typer.prompt(f"Zur Bestätigung den Namen „{zeile['name']}“ eingeben") != zeile["name"]:
            typer.echo("Der Name stimmt nicht. Nichts gelöscht.", err=True)
            raise typer.Exit(1)
        konten.entfernen(con, zeile["id"])
    except konten.KontoFehler as fehler:
        typer.echo(str(fehler), err=True)
        raise typer.Exit(1) from None
    finally:
        con.close()
    typer.echo(f"„{zeile['name']}“ und alle Daten sind gelöscht.")
