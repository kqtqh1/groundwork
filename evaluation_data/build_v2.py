"""Authoring script for evaluation_data/v2. The markdown files and cases.json it writes are the source of truth.

v2 keeps the v1 documents, questions and evidence sentences, and embeds each v1 document in a much longer
synthetic document: realistic surrounding sections plus near-miss passages that share keywords with the
questions but do not answer them. All organizations, people and figures are fictional.

Run: uv run python evaluation_data/build_v2.py
"""
import json
from pathlib import Path

HERE = Path(__file__).parent
V1, OUT = HERE / "v1", HERE / "v2"

v1_corpus = json.loads((V1 / "corpus.json").read_text(encoding="utf-8"))
v1_cases = json.loads((V1 / "cases.json").read_text(encoding="utf-8"))["cases"]
TEXT = {p["id"]: p["text"] for d in v1_corpus["documents"] for p in d["passages"]}


def doc(title, sections, evidence):
    """sections: [(heading, [sentence or evidence id, ...])]. Every v1 passage of the document must be placed."""
    placed = set()
    parts = [f"# {title}"]
    for heading, sentences in sections:
        body = []
        for s in sentences:
            if s in evidence:
                placed.add(s)
                body.append(TEXT[s])
            else:
                body.append(s)
        parts.append(f"## {heading}\n\n" + " ".join(body))
    assert placed == set(evidence), (title, set(evidence) - placed)
    return "\n\n".join(parts) + "\n"


def catalogue(prefix, items):
    return [f"{prefix}-{code} applies to {item}." for code, item in items]


# ---------------------------------------------------------------- stores (English)

def store(name, cur, prefix, ev, codes, extra=()):
    """ev maps section key -> evidence ids placed in that section."""
    e = lambda key: ev.get(key, [])
    return [
        ("About this policy", [
            f"This policy explains how {name} handles orders, deliveries, returns and after-sales service.",
            "It applies to purchases made on our website, in our mobile app and at our own branches.",
            "We review the policy every year and publish any change on this page with its effective date.",
            "If a translated version differs from the English text, the English text applies.",
            "Nothing in this policy limits the rights you have under consumer protection law.",
            "Questions about the policy can be sent to our customer care team through the contact form.", *e("about")]),
        ("Placing an order", [
            "Orders are confirmed by email within a few minutes of payment.",
            "We accept major credit cards, debit cards, digital wallets and bank transfers.",
            "Bank transfer orders are held until the payment clears, which can take up to two working days.",
            "You can change the delivery address until the order is packed.",
            "Orders that have already been packed can no longer be edited, but they can be returned after delivery.",
            "If an item sells out after you order it, we cancel that item, tell you by email and charge only for the rest.",
            "Large orders for businesses and schools are handled by our corporate sales team.", *e("orders")]),
        ("Shipping", [
            "We deliver to every address in the country, including post office boxes for small parcels.",
            *e("shipping"),
            "Parcels are handled by two national carriers, chosen automatically from your address.",
            "A tracking link is sent as soon as the parcel leaves our warehouse.",
            "Deliveries to remote islands can take up to three extra days.",
            "Oversized items such as tents and luggage sets ship separately from the rest of the order.",
            "An adult must sign for high-value parcels."]),
        ("Problems with a delivery", [
            "Check your parcel as soon as it arrives and keep the packaging until you have inspected the contents.",
            "Report crushed or wet packaging to the carrier's driver if you can, and to us within 48 hours.",
            "If a parcel shows as delivered but you cannot find it, check with neighbours and your building reception first.",
            "We open an investigation with the carrier for every missing parcel and reply within three working days.",
            "Missing items are re-sent free of charge once the investigation confirms the loss.",
            "Photos of the damage help us settle a claim faster.", *e("problems")]),
        ("Returning an item", [
            "Items must be returned unused, clean and with the original tags attached.",
            *e("returns"),
            "Footwear should only be tried on indoors, on a clean surface.",
            "Swimwear and underwear can only be returned with the hygiene seal intact.",
            "Print the prepaid return label from your account, or ask for one at any branch.",
            "Pack items securely, in the original box where possible.",
            "Exchanges for a different size or colour are processed as a new order.",
            "Personalised items cannot be returned unless they are faulty."]),
        ("Refunds", [
            *e("refunds"),
            "Refunds go back to the original payment method.",
            "Shipping charges are refunded only when an item was faulty or we sent the wrong item.",
            "Items returned damaged or incomplete may receive a partial refund.",
            "We email you when your return has been inspected and the refund approved.",
            "Orders paid partly with a gift card are refunded to the gift card first."]),
        ("Repairs and after-sales service", [
            *e("repairs"),
            "Our repair service covers broken zips, seams, straps and buckles caused by normal use.",
            "Damage from accidents, misuse or airline handling is not covered.",
            "Send the item to our repair centre with a short description of the fault.",
            "We repair the item, replace it, or offer an equivalent product when a repair is not possible.",
            "Repaired items are returned free of charge.",
            "Items bought from other retailers can be repaired for a quoted fee."]),
        ("Click and collect", [
            "Click-and-collect orders are usually ready two hours after you order.",
            "Wait for the ready-for-pickup email before you travel to the branch.",
            "Bring the order number and a photo ID.",
            "Someone else can collect your order if you name them at checkout.",
            *e("pickup"),
            "Pickup desks open from 9:00 to 19:00, Monday to Saturday.",
            "Uncollected orders go back to the warehouse after ten days and are cancelled."]),
        ("Coverage codes", [
            "Each product carries a coverage code on its label.",
            "The code tells our staff which care, return and repair rules apply.",
            *catalogue(prefix, codes[:6]), *e("codes")]),
        ("More coverage codes", [
            "Codes are printed on the swing tag and on the order confirmation.",
            *catalogue(prefix, codes[6:]), *e("codes2"),
            "Ask a staff member if a label is missing or unreadable."]),
        ("Gift cards and store credit", [
            f"Gift cards are sold in amounts from 10 to 500 {cur}.",
            "Gift cards can be used online and at any branch.",
            "Several gift cards can be combined in one order.",
            "Lost gift cards can be replaced if you still have the card number.",
            "Store credit is issued when a return is approved for an item bought with a gift card.",
            *e("credit"),
            "Store credit can be split across several orders."]),
        ("Your account", [
            "An account lets you track orders, print return labels and save delivery addresses.",
            "Reset your password from the sign-in page using the email address on the account.",
            "We never ask for your password by phone or email.",
            "Order history is kept for as long as the account is open.",
            "You can close your account at any time from the account settings page.",
            "Closing an account does not cancel orders that have already shipped.", *e("account")]),
        ("Privacy", [
            "We collect the details needed to deliver your order and to provide after-sales service.",
            "Payment card numbers are processed by our payment provider and never stored on our servers.",
            "Marketing emails are only sent if you opt in, and every email has an unsubscribe link.",
            *e("privacy"),
            "We share delivery details only with the carrier handling your parcel.",
            "You can ask for a copy of the personal data we hold about you.",
            "Requests to delete personal data are completed within thirty days."]),
        ("Caring for your products", [
            "Clean bags and luggage with a damp cloth and mild soap; do not use bleach.",
            "Let wet boots dry at room temperature, away from radiators.",
            "Re-proof waterproof jackets once a season with a wash-in treatment.",
            "Store tents completely dry to prevent mould.",
            "Leather goods benefit from conditioner every few months.",
            "Follow the care label on each product, which overrides this general advice."]),
        ("Sizing", [
            "Size charts are on every product page and are measured on the garment, not the body.",
            "If you are between sizes, choose the larger size for jackets and the smaller size for base layers.",
            "Boot sizes follow European sizing, with a conversion table on the product page.",
            "Bag capacity is listed in litres and measured with the main compartment fully packed.",
            "Our customer care team can measure a specific item for you on request.",
            "Children's sizes are listed by age and by height."]),
        *extra,
        ("Contact us", [
            "Customer care answers chat messages from 8:00 to 20:00, Monday to Saturday.",
            "Email replies are usually sent within one working day.",
            "For order questions, have your order number ready.",
            "Complaints are acknowledged within two working days and answered within ten.",
            "If you are not satisfied with our answer, you can contact the national consumer mediation service.",
            *e("contact")]),
    ]


ASTER_CODES = [("11", "hiking boots and trail shoes"), ("12", "rain jackets"), ("14", "insulated jackets"),
               ("17", "backpacks under 30 litres"), ("18", "backpacks of 30 litres or more"),
               ("21", "tents and shelters"), ("23", "sleeping bags"), ("27", "camping stoves"),
               ("80", "trekking poles"), ("84", "hydration bladders"), ("88", "camp chairs")]
BIRCH_CODES = [("110", "work boots"), ("115", "safety helmets"), ("120", "high-visibility vests"),
               ("125", "tool belts"), ("130", "gloves"), ("140", "duffel bags"),
               ("150", "rolling luggage"), ("160", "laptop sleeves"), ("170", "rain covers"),
               ("180", "insulated flasks"), ("190", "lunch boxes")]
MABUHAY_CODES = [("01", "rice and grains"), ("02", "canned goods"), ("03", "fresh produce"),
                 ("04", "frozen food"), ("05", "household cleaning products"), ("06", "baby care"),
                 ("07", "small kitchen appliances"), ("08", "school supplies"), ("09", "pet food"),
                 ("10", "beverages"), ("11", "personal care products")]

aster_ev = dict(shipping=["A2", "A8"], returns=["A4"], refunds=["A1", "A7"], repairs=["A5"], pickup=["A6"],
                codes=["A3"], codes2=["A9"], credit=["A10"])
aster_sections = store("Aster Outfitters", "dollars", "AX", aster_ev, ASTER_CODES)

DOCS = {
    "aster-policy": doc("Aster Outfitters customer policy", aster_sections, [p for ids in aster_ev.values() for p in ids]),
    "birch-policy": doc("Birch Supply customer policy", store(
        "Birch Supply", "dollars", "BS",
        dict(shipping=["B2", "B7"], returns=["B3"], refunds=["B1", "B6"], repairs=["B4"], pickup=["B5"],
             credit=["B9"], privacy=["B8"]), BIRCH_CODES),
        ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B9"]),
    "mabuhay-mart": doc("Mabuhay Mart customer policy", store(
        "Mabuhay Mart", "pesos", "MM",
        dict(shipping=["MB2", "MB5"], returns=["MB3"], refunds=["MB1"], pickup=["MB4"]), MABUHAY_CODES),
        ["MB1", "MB2", "MB3", "MB4", "MB5"]),
}

# The mirror republishes Aster's policy verbatim, with a partner notice. M1 and M2 repeat A1 and A2 word for word.
assert TEXT["M1"] == TEXT["A1"] and TEXT["M2"] == TEXT["A2"]
mirror = [("About this copy", [
    "This page reproduces the Aster Outfitters customer policy for shoppers on our partner marketplace.",
    "The text below is copied from the seller's own website and has not been edited.", "M3",
    "Marketplace customer service can help with orders placed on the marketplace.",
    "For questions about the policy itself, contact Aster Outfitters directly.",
    "We refresh this copy whenever the seller tells us about a change."])] + aster_sections
# Sections from the Aster policy carry Aster's own evidence sentences, so map them to mirror ids where identical.
DOCS["aster-mirror"] = doc("Aster Outfitters policy as republished by a partner marketplace", mirror,
                           ["M3", *[p for ids in aster_ev.values() for p in ids]])
# ---------------------------------------------------------------- store (Filipino)

DOCS["tindahan-dalisay"] = doc("Patakaran ng Tindahang Dalisay", [
    ("Tungkol sa patakarang ito", [
        "Ipinapaliwanag ng patakarang ito kung paano pinangangasiwaan ng Tindahang Dalisay ang mga order, paghahatid at pagbabalik.",
        "Saklaw nito ang mga bilihin sa aming website, sa aming app at sa aming mga sangay.",
        "Sinusuri namin ang patakaran taun-taon at inilalathala rito ang anumang pagbabago.",
        "Kung may hindi pagkakatugma sa salin, ang bersyong Filipino ang susundin.",
        "Hindi binabawasan ng patakarang ito ang inyong mga karapatan bilang mamimili ayon sa batas.",
        "Maaaring ipadala ang mga tanong sa aming customer care gamit ang contact form."]),
    ("Pag-order", [
        "Kinukumpirma ang order sa pamamagitan ng email ilang minuto matapos ang bayad.",
        "Tumatanggap kami ng credit card, debit card, GCash at bank transfer.",
        "Ang mga order na binayaran sa bank transfer ay inihahanda lamang kapag pumasok na ang bayad.",
        "Maaari pang palitan ang address hangga't hindi pa naiimpake ang order.",
        "Kapag naubos ang isang produkto matapos kayong mag-order, kakanselahin namin ito at sisingilin lamang ang natitira.",
        "Ang malalaking order para sa negosyo ay hinahawakan ng aming corporate sales team."]),
    ("Pagpapadala", [
        "TD2",
        "Naghahatid kami sa lahat ng lalawigan sa bansa.",
        "Dalawang courier ang humahawak ng mga parsela, depende sa inyong address.",
        "Makakatanggap kayo ng tracking link kapag umalis na ang parsela sa aming bodega.",
        "Maaaring abutin ng tatlong karagdagang araw ang paghahatid sa malalayong isla.",
        "TD5",
        "Kailangang may pipirma na nasa hustong gulang para sa mga parselang mataas ang halaga."]),
    ("Mga problema sa paghahatid", [
        "Suriin agad ang parsela pagdating nito at itago ang balot hanggang matingnan ang laman.",
        "Iulat sa amin ang sira o basang balot sa loob ng 48 oras.",
        "Kung nakasaad na naihatid na ngunit wala ang parsela, magtanong muna sa mga kapitbahay o sa guwardiya ng gusali.",
        "Nagbubukas kami ng imbestigasyon sa courier para sa bawat nawawalang parsela.",
        "Ipapadala naming muli nang libre ang nawawalang produkto kapag nakumpirma ang pagkawala.",
        "Nakakatulong ang mga larawan ng sira upang mapabilis ang pag-aayos ng reklamo."]),
    ("Pagbabalik ng produkto", [
        "Dapat ibalik ang produkto nang hindi pa nagagamit, malinis at may orihinal na tag.",
        "TD3",
        "Ang damit-panloob at swimwear ay maibabalik lamang kung buo pa ang selyo.",
        "Maaaring i-print ang return label mula sa inyong account o humingi nito sa alinmang sangay.",
        "Ibalot nang maayos ang produkto, sa orihinal na kahon kung maaari.",
        "Ang pagpapalit ng sukat o kulay ay itinuturing na bagong order.",
        "Hindi maibabalik ang mga personalized na produkto maliban kung may depekto."]),
    ("Refund", [
        "TD1",
        "Ibinabalik ang refund sa orihinal na paraan ng pagbabayad.",
        "Ibinabalik lamang ang bayad sa pagpapadala kung may depekto ang produkto o mali ang naipadala namin.",
        "Maaaring bahagi lamang ang i-refund kung sira o kulang ang ibinalik na produkto.",
        "Padadalhan namin kayo ng email kapag nasuri na ang ibinalik na produkto.",
        "Ang order na binayaran gamit ang gift card ay unang ibinabalik sa gift card."]),
    ("Pag-aayos at serbisyo", [
        "Saklaw ng aming serbisyo sa pag-aayos ang sirang zipper, tahi at hawakan dahil sa karaniwang paggamit.",
        "Hindi saklaw ang sira dahil sa aksidente o maling paggamit.",
        "Ipadala ang produkto sa aming repair center kasama ang maikling paglalarawan ng sira.",
        "Aayusin, papalitan, o bibigyan namin kayo ng katumbas na produkto kung hindi na ito maaayos.",
        "Libre ang pagbabalik ng naayos na produkto sa inyo.",
        "May bayad ang pag-aayos ng mga produktong binili sa ibang tindahan."]),
    ("Oras ng tindahan", [
        "Bukas ang aming mga sangay mula 9:00 hanggang 19:00, Lunes hanggang Sabado.",
        "TD4",
        "Sa mga pista opisyal, inilalathala namin ang espesyal na oras sa aming Facebook page.",
        "Ang mga order para sa pickup ay karaniwang handa dalawang oras matapos mag-order.",
        "Magdala ng order number at valid ID kapag kukunin ang order.",
        "Ibinabalik sa bodega at kinakansela ang order na hindi nakuha sa loob ng sampung araw."]),
    ("Mga code ng produkto", [
        "May code ng saklaw ang bawat produkto sa label nito.",
        "TD-01 para sa bigas at butil.", "TD-02 para sa de-lata.", "TD-03 para sa sariwang gulay at prutas.",
        "TD-04 para sa frozen na pagkain.", "TD-05 para sa panlinis ng bahay.", "TD-06 para sa gamit ng sanggol.",
        "TD-07 para sa maliliit na kasangkapan sa kusina.", "TD-08 para sa gamit sa paaralan.",
        "Magtanong sa aming kawani kung walang code ang label."]),
    ("Gift card", [
        "Mabibili ang gift card mula 500 hanggang 10,000 piso.",
        "Magagamit ang gift card online at sa alinmang sangay.",
        "Maaaring pagsamahin ang ilang gift card sa iisang order.",
        "Mapapalitan ang nawalang gift card kung hawak pa ninyo ang numero nito.",
        "Hindi maaaring ipalit sa pera ang gift card.",
        "Hindi nag-e-expire ang balanse ng gift card."]),
    ("Inyong account", [
        "Sa account, masusubaybayan ninyo ang mga order at mai-print ang return label.",
        "I-reset ang password mula sa sign-in page gamit ang email ng account.",
        "Hindi kailanman namin hihingin ang inyong password sa telepono o email.",
        "Itinatago ang kasaysayan ng order hangga't bukas ang account.",
        "Maaari ninyong isara ang account anumang oras mula sa settings.",
        "Hindi nakakansela ang mga order na naipadala na kapag isinara ang account."]),
    ("Privacy", [
        "Kinokolekta lamang namin ang impormasyong kailangan sa paghahatid at serbisyo.",
        "Ang numero ng card ay pinoproseso ng aming payment provider at hindi iniimbak sa aming server.",
        "Nagpapadala lamang kami ng marketing email kung pumayag kayo, at may unsubscribe link ang bawat isa.",
        "Ibinabahagi lamang namin ang detalye ng paghahatid sa courier na may hawak ng parsela.",
        "Maaari kayong humingi ng kopya ng personal na impormasyong hawak namin.",
        "Tinatapos ang kahilingang burahin ang personal na impormasyon sa loob ng tatlumpung araw."]),
    ("Pag-aalaga ng produkto", [
        "Linisin ang mga bag gamit ang basang tela at banayad na sabon; huwag gumamit ng bleach.",
        "Patuyuin ang basang sapatos sa karaniwang temperatura, malayo sa init.",
        "Itago ang bigas sa malamig at tuyong lugar na may takip.",
        "Sundin ang petsa ng expiration na nakasulat sa bawat pakete.",
        "Ilagay agad sa freezer ang frozen na pagkain pagdating ng order.",
        "Sundin ang label ng bawat produkto, na mas nangingibabaw kaysa sa pangkalahatang payong ito."]),
    ("Makipag-ugnayan", [
        "Sumasagot ang customer care sa chat mula 8:00 hanggang 20:00, Lunes hanggang Sabado.",
        "Karaniwang sinasagot ang email sa loob ng isang araw ng trabaho.",
        "Ihanda ang inyong order number para sa mga tanong tungkol sa order.",
        "Kinikilala ang mga reklamo sa loob ng dalawang araw ng trabaho at sinasagot sa loob ng sampu.",
        "Kung hindi kayo nasiyahan, maaari kayong lumapit sa DTI."]),
], ["TD1", "TD2", "TD3", "TD4", "TD5"])

# ---------------------------------------------------------------- technology

DOCS["nimbus-docs"] = doc("Nimbus DB documentation, version 4.2", [
    ("Overview", [
        "Nimbus DB is a key-value and document database for small and medium workloads.",
        "It runs as a single server process or as a primary with read replicas.",
        "Data is stored on local disk in an append-only log with periodic compaction.",
        "Clients connect over TCP using the Nimbus wire protocol, version 2 or 3.",
        "This documentation covers version 4.2. Older versions have their own documentation set.",
        "Commands in this guide assume a Linux server; Windows and macOS builds behave the same unless noted."]),
    ("Installation", [
        "Download the package for your platform from the releases page and verify the checksum.",
        "The server needs at least 2 GB of memory and a filesystem that supports atomic renames.",
        "Run nimbus init to create the data directory, then nimbus start to launch the server.",
        "The package installs a system service that starts Nimbus DB at boot.",
        "Containers should mount the data directory as a volume so data survives restarts.",
        "Upgrading in place keeps your data; read the upgrade notes first."]),
    ("Network settings", [
        "N1",
        "Change the client port with NIMBUS_PORT or the port key in nimbus.toml.",
        "The metrics endpoint listens on port 9400 and serves Prometheus text format.",
        "The replication listener uses port 7401 between primary and replicas.",
        "Bind to a specific interface with NIMBUS_BIND; the default binds to all interfaces.",
        "Firewalls must allow the client port for applications and the replication port between nodes."]),
    ("Connections", [
        "N2",
        "Idle connections are closed after 30 minutes without traffic.",
        "Client libraries keep a pool of connections; size the pool below the server limit.",
        "Each connection uses about 256 KB of memory on the server.",
        "When the limit is reached, new clients receive a busy error and should retry with backoff.",
        "Administrative connections from the local socket are not counted against the limit."]),
    ("Security", [
        "N4",
        "Certificates are read from the paths in NIMBUS_TLS_CERT and NIMBUS_TLS_KEY.",
        "Users authenticate with a password or a client certificate.",
        "Roles grant read, write or admin rights on each keyspace.",
        "Audit logging records logins, role changes and schema changes.",
        "Passwords are stored as salted hashes; Nimbus DB never logs them."]),
    ("Snapshots and backups", [
        "N3",
        "A snapshot is a consistent copy of all keyspaces at one point in time.",
        "Change the schedule with snapshot_interval in nimbus.toml.",
        "Run nimbus snapshot now to take an extra snapshot before maintenance.",
        "Copy snapshots to another machine or object storage for off-site backups.",
        "Restoring a snapshot replaces the current data, so stop writes first."]),
    ("Query planner", [
        "The planner chooses between index scans and full scans using table statistics.",
        "N5",
        "Statistics are refreshed automatically after large writes.",
        "Use EXPLAIN to see the plan chosen for a query.",
        "Queries that run longer than 2 seconds are written to the slow query log.",
        "Hints can force an index when the statistics are misleading."]),
    ("Wire protocol", [
        "Clients and server negotiate the protocol version when the connection opens.",
        "Protocol version 3 adds streaming results and request cancellation.",
        "Protocol version 2 remains supported for older client libraries.",
        "N6",
        "Clients that still use the legacy protocol must upgrade their library before connecting.",
        "Messages are length-prefixed and encoded with MessagePack."]),
    ("Replication", [
        "A primary streams its write log to one or more read replicas.",
        "Replicas apply changes in order and can serve read-only queries.",
        "Replication lag is reported in the metrics endpoint as nimbus_replica_lag_seconds.",
        "If the primary fails, promote a replica with nimbus promote.",
        "Replicas must run the same minor version as the primary.",
        "Writes sent to a replica are rejected with a read-only error."]),
    ("Logging", [
        "N7",
        "Set the level with NIMBUS_LOG_LEVEL to error, warn, info or debug.",
        "Logs are written to the logs folder inside the data directory.",
        "Each line is a JSON object with a timestamp, level and message.",
        "Debug logging is verbose and should only be enabled while investigating a problem.",
        "Send logs to a central system by tailing the files or by enabling syslog output."]),
    ("Limits", [
        "Keys can be up to 1 KB long.",
        "Values can be up to 16 MB.",
        "A single transaction can change up to 10,000 keys.",
        "A server can hold up to 4,096 keyspaces.",
        "Queries return at most 100,000 rows unless streaming is used.",
        "Index names can be up to 128 characters long."]),
    ("Troubleshooting", [
        "If the server will not start, check the log for a data directory lock left by a crashed process.",
        "A busy error means the connection limit is reached; check for connection leaks in the application.",
        "Slow startup after a crash is normal while the write log is replayed.",
        "Disk full errors stop all writes until space is freed.",
        "Clock differences between primary and replicas make lag figures unreliable.",
        "Contact support with the output of nimbus diagnose when you open a ticket."]),
], ["N1", "N2", "N3", "N4", "N5", "N6", "N7"])

DOCS["nimbus-blog"] = doc("Nimbus DB release announcement, March 2026", [
    ("Introducing the spring release", [
        "Today we are shipping the spring release of Nimbus DB, our largest update in two years.",
        "It focuses on throughput, simpler operations and a cleaner security story.",
        "Thank you to everyone who tested the preview builds and reported issues.",
        "Packages are available now for Linux, Windows and macOS.",
        "Container images are published under the usual tags.",
        "Read on for the highlights, then see the upgrade guide before you update production servers."]),
    ("A new default port", [
        "L1",
        "Existing installations that set the port explicitly keep their configured value.",
        "Client libraries released this month try the new default first.",
        "Update firewall rules if you relied on the old default.",
        "The metrics and replication ports are unchanged.",
        "The change only affects new installations and configurations without a port setting."]),
    ("More connections, less memory", [
        "L2",
        "Each connection now uses about 40 percent less memory on the server.",
        "Connection setup is faster because authentication results are cached for the session.",
        "Idle connections are still closed after 30 minutes.",
        "Applications with very large pools should still size them below the server limit.",
        "We measured these figures on an eight-core test server."]),
    ("Faster writes", [
        "Write throughput improved by up to 35 percent in our benchmarks.",
        "Compaction now runs in the background with lower priority.",
        "Large transactions no longer block readers while they commit.",
        "The write log is flushed in groups, which reduces disk operations.",
        "Most workloads see the gain without configuration changes.",
        "Benchmarks used the public test suite on default settings."]),
    ("Backups", [
        "L3",
        "Snapshots now compress by default, which saves about half of the disk space.",
        "A new command verifies a snapshot without restoring it.",
        "Off-site copies can be uploaded directly to object storage.",
        "Restores are up to twice as fast for large keyspaces.",
        "The snapshot format is backward compatible with earlier releases."]),
    ("Security improvements", [
        "Certificate reloading no longer requires a server restart.",
        "Audit logs now record failed logins with the client address.",
        "Password hashing uses a stronger algorithm for new and changed passwords.",
        "Role changes take effect immediately on open connections.",
        "We completed an external security review before the release.",
        "Thanks to the researchers who reported issues through our disclosure program."]),
    ("Deprecations", [
        "L5",
        "Protocol version 2 is supported, and version 3 is recommended for new clients.",
        "The old text-based admin console is deprecated in favour of the new command-line tool.",
        "Configuration keys renamed in this release still work but log a warning.",
        "Deprecated features stay for at least two releases before removal.",
        "Check the warnings in your server log before upgrading."]),
    ("Community", [
        "L4",
        "More than 60 contributors sent changes for this release.",
        "Our next community meetup will be held online in May.",
        "We also sponsored a student workshop on database internals in Porto.",
        "The forum is the best place to ask questions and share feedback.",
        "New contributors can start with issues labelled good first issue."]),
    ("Upgrade guide", [
        "Back up your data and take a snapshot before upgrading.",
        "Upgrade replicas first, then the primary.",
        "Check that client libraries support the version you are upgrading to.",
        "Read the configuration warnings in the log after the first start.",
        "Rolling back is supported by restoring the snapshot taken before the upgrade.",
        "Contact support if an upgrade fails partway through."]),
    ("What comes next", [
        "We are working on point-in-time recovery for the next release.",
        "Query hints will become available in the SQL-like query language.",
        "We plan to publish a long-term support schedule this summer.",
        "Better observability, with traces for slow queries, is also on the roadmap.",
        "Dates are estimates and may change.",
        "Tell us on the forum which features matter most to you."]),
    ("Performance details", [
        "Read latency at the 99th percentile dropped from 4.1 to 2.7 milliseconds in our tests.",
        "Startup after a clean shutdown is now under one second for most data sets.",
        "Memory use during compaction is capped at a configurable limit.",
        "Index builds run in parallel across available cores.",
        "Full results and the test scripts are in the benchmarks repository.",
        "Your results will vary with hardware and workload."]),
    ("Thank you", [
        "This release was made by a small core team and a generous community.",
        "Special thanks to the companies that ran early builds in staging.",
        "Documentation for this release is being updated over the coming weeks.",
        "Report problems on the issue tracker with your version and platform.",
        "Happy upgrading.",
        "The Nimbus DB team."]),
], ["L1", "L2", "L3", "L4", "L5"])

# ---------------------------------------------------------------- business

DOCS["orchid-report"] = doc("Orchid Foods second-quarter 2026 report", [
    ("Message from the chief executive", [
        "The second quarter was a period of steady growth for Orchid Foods.",
        "Customers responded well to our expanded fresh food range and longer opening hours.",
        "We continued to invest in our stores, our people and our supply chain.",
        "Food inflation eased during the quarter, which helped household budgets.",
        "I thank our employees, suppliers and shareholders for their support.",
        "We remain focused on value, freshness and convenience."]),
    ("Financial highlights", [
        "O1",
        "Gross margin improved to 27.4 percent from 26.8 percent.",
        "Online sales grew 31 percent and now make up 9 percent of the total.",
        "Average basket size rose 4 percent.",
        "Cash at the end of the quarter was 14.3 million dollars.",
        "The company had no borrowings at quarter end."]),
    ("Sales by category", [
        "Fresh produce contributed 13.9 million dollars of sales.",
        "Packaged groceries contributed 17.6 million dollars.",
        "Bakery and prepared meals contributed 8.1 million dollars.",
        "Household and personal care contributed 6.4 million dollars.",
        "Other categories, including pharmacy counters, contributed the remainder.",
        "Category figures are unaudited and rounded."]),
    ("Costs", [
        "O2",
        "Staff costs were the largest expense, followed by rent and utilities.",
        "Electricity costs fell as new stores use efficient refrigeration.",
        "Marketing spending rose to support store openings.",
        "Distribution costs per case were flat.",
        "One-off costs for system upgrades were small."]),
    ("Profit", [
        "O4",
        "Earnings per share were 0.31 dollars.",
        "The effective tax rate was 25 percent.",
        "Profit benefited from a better product mix and lower waste.",
        "Store-level profit improved in every region.",
        "Interest income on cash balances was minor."]),
    ("Store network", [
        "O3",
        "We refurbished six existing stores in Metro Manila.",
        "Two smaller convenience formats opened on university campuses as a trial.",
        "The total network now has 58 stores.",
        "Pharmacy counters were added to five stores.",
        "Each new store reached its sales target within eight weeks."]),
    ("Our people", [
        "O5",
        "Employees completed an average of 14 hours of training in the quarter.",
        "We promoted 46 employees to supervisor and manager roles.",
        "Staff turnover fell to 3.2 percent for the quarter.",
        "A new scholarship program supports employees' children in college.",
        "We continue to pay above the regional minimum wage."]),
    ("Returns to shareholders", [
        "O6",
        "The dividend will be paid on 15 September to shareholders on record on 29 August.",
        "The board did not approve a share buyback this quarter.",
        "Our dividend policy is to pay out between 30 and 40 percent of profit.",
        "The board will review the dividend policy at year end.",
        "Shareholders can reinvest dividends through our registrar."]),
    ("Supply chain", [
        "Our second distribution centre near Cebu began operating in May.",
        "Direct sourcing from farmer cooperatives reached 22 percent of fresh produce.",
        "Food waste fell 11 percent thanks to better ordering tools.",
        "Delivery trucks now run on optimized routes, which cut fuel use.",
        "Supplier payment terms remain at 30 days.",
        "We audited 40 suppliers on food safety during the quarter."]),
    ("Sustainability", [
        "Solar panels now supply 18 percent of store electricity.",
        "Plastic bags were removed from all stores in June.",
        "Unsold food is donated to local food banks.",
        "Our refrigerants are being replaced with low-impact alternatives.",
        "We will publish a full sustainability report in March.",
        "Water use per store fell 6 percent."]),
    ("Outlook", [
        "We expect sales growth to continue in the third quarter.",
        "We plan to open three more stores before the end of the year.",
        "Food prices are expected to stay stable.",
        "Investment in online delivery will continue.",
        "We do not provide a numerical forecast.",
        "Risks include weather events, supplier disruption and competition."]),
    ("Governance", [
        "The audit committee met twice during the quarter.",
        "An independent director joined the board in April.",
        "There were no related-party transactions above the reporting threshold.",
        "These results have been reviewed but not audited by our external auditor.",
        "The annual meeting of shareholders was held on 20 May.",
        "Minutes of the meeting are available on our website."]),
], ["O1", "O2", "O3", "O4", "O5", "O6"])

DOCS["orchid-news"] = doc("Metro Business Daily article on Orchid Foods", [
    ("Grocer posts higher sales", [
        "W1",
        "The figure was released in a statement to the stock exchange on Thursday.",
        "Shares in the company rose 3 percent in morning trading.",
        "The results beat the average forecast of five analysts surveyed by this newspaper.",
        "Orchid said demand for fresh food was strong.",
        "The company will hold a call with investors next week."]),
    ("Expansion in the south", [
        "W2",
        "The new stores are larger than the chain's older branches.",
        "Local officials welcomed the jobs created by the openings.",
        "The company said it is looking at sites in Iloilo and Bacolod.",
        "Rents in new shopping centres have risen this year.",
        "Orchid did not say how much the new stores cost to build."]),
    ("Competition", [
        "W5",
        "The two chains compete for the same middle-income shoppers.",
        "Palm Basket has focused on discount pricing and private-label products.",
        "Larger national supermarket groups are also expanding in the region.",
        "Analysts expect price competition to continue through the year.",
        "Online grocery delivery is a growing battleground."]),
    ("Workforce", [
        "W3",
        "Orchid has hired mostly from the communities around its new stores.",
        "Union representatives said talks on a new contract were cordial.",
        "The chain introduced a scholarship for employees' children earlier this year.",
        "Retail wages in the region rose about 5 percent last year.",
        "Staff shortages have eased since last year."]),
    ("Merger talk", [
        "W4",
        "Two people familiar with the matter said informal talks had taken place earlier in the year.",
        "Neither person was authorized to speak publicly.",
        "Industry consolidation has been a theme across the region.",
        "Any deal would need approval from the competition regulator.",
        "Orchid's largest shareholders have not commented."]),
    ("What analysts say", [
        "Analysts praised the company's control of costs.",
        "One analyst said online sales could become a larger share of revenue.",
        "Another warned that new store openings could squeeze profit margins next year.",
        "Most analysts kept their buy ratings on the shares.",
        "Price targets were raised by between 5 and 10 percent.",
        "A minority view is that expansion is moving too fast."]),
    ("Market context", [
        "Consumer spending in the region grew for the fourth quarter in a row.",
        "Inflation slowed to its lowest level in three years.",
        "Supermarkets have gained share from traditional wet markets.",
        "Rising incomes are changing what shoppers buy.",
        "Convenience stores are also growing quickly.",
        "Economists expect interest rates to stay unchanged."]),
    ("Share price", [
        "Orchid's shares have gained 18 percent this year.",
        "The stock trades at about 16 times expected earnings.",
        "Trading volume was twice the daily average on Thursday.",
        "The company has about 30 million shares outstanding.",
        "Foreign investors own about a quarter of the shares.",
        "The shares were first listed in 2019."]),
    ("Company background", [
        "Orchid Foods was founded in 1998 as a single store in Mandaue.",
        "The family of the founder still owns a large stake.",
        "The chain is known for its fresh produce and bakery sections.",
        "It operates stores in the Visayas and Mindanao.",
        "It added pharmacy counters to some stores this year.",
        "Its distribution centre near Cebu opened in May."]),
    ("Suppliers", [
        "Farmers who sell to Orchid said prices were fair but payments were sometimes slow.",
        "The company said it pays suppliers within 30 days.",
        "Orchid buys about a fifth of its fresh produce directly from cooperatives.",
        "Fishing communities supply much of its seafood counter.",
        "Several suppliers said they hoped to grow with the chain.",
        "Food safety audits have become stricter, suppliers said."]),
    ("Online sales", [
        "Orchid's delivery app was launched in 2023.",
        "Customers can choose two-hour delivery in major cities.",
        "The company says online orders have a larger average basket.",
        "Delivery is handled by a mix of company drivers and partner couriers.",
        "Online grocery shopping remains a small share of the total market.",
        "Rivals have launched similar apps this year."]),
    ("What comes next", [
        "Orchid will report third-quarter results in November.",
        "Investors will watch whether sales growth holds as new stores mature.",
        "Analysts will also look for an update on online delivery costs.",
        "The company holds its investor day in October.",
        "Further store openings are planned before the end of the year.",
        "This article was updated with comments from analysts."]),
], ["W1", "W2", "W3", "W4", "W5"])

# ---------------------------------------------------------------- education

DOCS["lakeview-handbook"] = doc("Lakeview College student handbook 2026", [
    ("Welcome", [
        "Welcome to Lakeview College. This handbook explains the rules and services that apply to all students.",
        "It covers the 2026 academic year.",
        "Program-specific rules are published by each department.",
        "If this handbook and a department rule disagree, the department rule applies to that program.",
        "Updates are announced on the student portal.",
        "Keep this handbook for reference throughout the year."]),
    ("Academic calendar", [
        "The first semester begins on 12 January 2026.",
        "H4",
        "Midterm examinations take place in week 9.",
        "The semester break runs from 6 to 17 April 2026.",
        "Final examinations take place in weeks 17 and 18.",
        "The second semester begins on 3 August 2026."]),
    ("Enrollment and study load", [
        "H2",
        "The maximum load is 21 units without written approval from the dean.",
        "Part-time students take fewer than 12 units and pay fees per unit.",
        "Students on scholarships must keep the load stated in their scholarship agreement.",
        "Cross-enrollment at another college needs approval from the registrar.",
        "Changes to your load must be completed through the student portal."]),
    ("Dropping and withdrawing", [
        "H1",
        "After that date, a withdrawal is recorded with a W mark.",
        "Withdrawals after week 12 need approval from the dean.",
        "Withdrawing may affect scholarships, visas and financial aid.",
        "Speak to your adviser before you withdraw from a course.",
        "Withdrawals are requested through the student portal."]),
    ("Grading", [
        "Grades range from 1.0, the highest, to 5.0, a failing grade.",
        "H5",
        "Students below that average are placed on academic probation for one semester.",
        "Graduation with honours requires an average of 1.75 or better.",
        "An incomplete grade must be completed within one year.",
        "Grade appeals must be filed within 15 days of the release of grades."]),
    ("Attendance", [
        "Students are expected to attend every class.",
        "Missing more than 20 percent of class hours may lead to a failing grade.",
        "Absences for illness need a medical certificate.",
        "Students representing the college at official events are excused.",
        "Late arrival of more than 15 minutes counts as an absence.",
        "Instructors announce their attendance rules in the course syllabus."]),
    ("Library", [
        "H3",
        "On Saturdays, the library opens from 8:00 to 17:00.",
        "Students may borrow up to 10 books at a time.",
        "Books are lent for two weeks and can be renewed once.",
        "Study rooms can be booked online for up to three hours.",
        "Online databases are available off campus with your student login."]),
    ("Fees", [
        "Fees are listed in the schedule of fees published before each semester.",
        "H6",
        "Fees can be paid in full or in three instalments.",
        "A late payment fee applies to missed instalments.",
        "Students with unpaid balances cannot receive grades or transcripts.",
        "Scholarship discounts are applied automatically."]),
    ("Student conduct", [
        "Students must treat classmates, staff and visitors with respect.",
        "Cheating and plagiarism are serious offences.",
        "Penalties range from a warning to expulsion.",
        "Students have the right to a hearing before a penalty is imposed.",
        "Harassment of any kind is not tolerated.",
        "Report concerns to the office of student affairs."]),
    ("Health and counselling", [
        "The campus clinic is open on weekdays during class hours.",
        "Counselling is free and confidential.",
        "Book an appointment through the student portal or at the clinic desk.",
        "Emergency contact numbers are posted in every building.",
        "Students with disabilities can request reasonable accommodations.",
        "Health insurance information is available from the clinic."]),
    ("Information technology", [
        "Every student receives a college email account.",
        "Campus Wi-Fi is available in all buildings.",
        "Printing credits are added to your student card each semester.",
        "Report lost student cards to security as soon as possible.",
        "Never share your password with anyone.",
        "Computer labs are open during library hours."]),
    ("Student organizations", [
        "Students can join more than 40 recognized organizations.",
        "New organizations need at least 15 members and a faculty adviser.",
        "Organizations must renew their recognition each year.",
        "Events on campus need approval from student affairs.",
        "Organizations may use campus rooms free of charge.",
        "The student council represents all students."]),
    ("Graduation", [
        "Students must apply for graduation one semester before they expect to finish.",
        "All fees must be paid before graduation.",
        "The graduation ceremony is held once a year in June.",
        "Diplomas are released after the ceremony.",
        "Students can graduate in absentia if they cannot attend.",
        "Alumni keep access to library services for one year."]),
], ["H1", "H2", "H3", "H4", "H5", "H6"])

DOCS["lakeview-faq"] = doc("Lakeview College registrar FAQ", [
    ("About this FAQ", [
        "These are answers to the questions the registrar's office hears most often.",
        "For anything not covered here, visit the registrar's counter or email the office.",
        "The counter is in the administration building, ground floor.",
        "Bring your student ID to every visit.",
        "Answers apply to undergraduate students unless stated otherwise.",
        "We update this page at the start of each semester."]),
    ("Registration", [
        "How do I register for classes? Use the student portal during your assigned registration window.",
        "When does my window open? Windows are assigned by year level and announced by email.",
        "F3",
        "Can I register for a full class? Join the waiting list and watch your email for an offer.",
        "Do I need my adviser's approval? First-year students do; others may register directly.",
        "What if the portal is down? Email the registrar and you will not be penalized for the delay."]),
    ("Study load", [
        "F2",
        "Can I take more than 21 units? Only with written approval from the dean.",
        "Does a lab count separately? Labs count as part of the course units.",
        "Do summer classes count toward my load? Summer has its own limit of 9 units.",
        "Can I change from full time to part time? Yes, before the end of week 2.",
        "Will part-time study affect my scholarship? Check the terms of your scholarship."]),
    ("Dropping classes", [
        "F1",
        "What happens after that? A withdrawal appears on your record as a W.",
        "Do I get money back if I drop? Refunds follow the schedule of fees.",
        "Can I drop my only class? Yes, but you will need to apply for a leave of absence.",
        "How do I drop? Use the student portal or submit the drop form at the counter.",
        "Will dropping affect my visa? International students should ask the international office first."]),
    ("Grades", [
        "When are grades released? About two weeks after the final examinations.",
        "How do I appeal a grade? File an appeal with the department within 15 days.",
        "What is an incomplete grade? It means work is outstanding; finish it within one year.",
        "Can I retake a course? Yes, and the higher grade counts toward your average.",
        "Why are my grades on hold? Usually because of an unpaid balance or a missing requirement.",
        "Where do I see my grades? On the student portal under Records."]),
    ("Transcripts and records", [
        "F5",
        "How do I request a transcript? Use the online request form and pay the fee.",
        "Can someone else pick up my transcript? Yes, with a signed authorization letter and both IDs.",
        "Are electronic transcripts available? Yes, sent directly to schools and employers.",
        "How do I correct my name on my records? Bring your birth certificate to the counter.",
        "Can I get a certificate of enrollment? Yes, usually on the same day."]),
    ("Fees and payments", [
        "Where do I pay? At the cashier or online through the student portal.",
        "Can I pay in instalments? Yes, in three instalments each semester.",
        "What if I miss an instalment? A late fee is added.",
        "Who do I ask about scholarships? The scholarship office in the student center.",
        "Are there discounts for siblings? Yes, a 10 percent discount for the younger sibling.",
        "Can my parents pay online? Yes, using your student number as the reference."]),
    ("Campus services", [
        "F4",
        "Where is lost and found? At the security office near the main gate.",
        "How do I replace my student ID? Report the loss and request a new card at the registrar.",
        "Is there a shuttle? Yes, between the main campus and the city terminal on weekdays.",
        "Where can I print? In the library and the computer labs.",
        "Is there a clinic? Yes, on the ground floor of the student center."]),
    ("Leave of absence", [
        "Can I take a semester off? Yes, apply for a leave of absence before the semester starts.",
        "How long can a leave last? Up to two semesters.",
        "Will I lose my place in the program? No, if you return within the approved period.",
        "Do I need to pay fees during a leave? Only a small records maintenance fee.",
        "How do I come back? File a return form one month before the semester starts.",
        "What if I don't come back? Your enrollment status changes to inactive."]),
    ("Graduation", [
        "When do I apply for graduation? One semester before you expect to finish.",
        "How do I know I have finished? Your adviser checks your program audit.",
        "When is the ceremony? Once a year in June.",
        "Can I graduate without attending? Yes, in absentia.",
        "When do I get my diploma? After the ceremony, if all fees are paid.",
        "Can I get a copy of my diploma? Yes, certified copies are available for a fee."]),
    ("International students", [
        "Do I need a student visa? Yes, for programs longer than six months.",
        "Who helps with visa papers? The international office.",
        "Must I take a full load? Visa rules usually require full-time study.",
        "Can I work while studying? Only with a permit, and for limited hours.",
        "Where do I report a change of address? To both the registrar and the international office.",
        "Is there an orientation? Yes, the week before classes start."]),
    ("Contact", [
        "The registrar's counter is open on weekdays from 8:00 to 17:00.",
        "It is closed on public holidays.",
        "Email replies take up to two working days.",
        "Phone lines are busiest during registration week.",
        "Use your college email for all requests.",
        "Bring your student ID when you visit the counter."]),
], ["F1", "F2", "F3", "F4", "F5"])

# ---------------------------------------------------------------- science

def sleep_study(ev, who, design, population, extra):
    e = lambda key: ev.get(key, [])
    return [
        ("Plain-language summary", [
            f"This page summarizes the study by {who} for readers without a research background.",
            "Sleep loss is common and has been linked to problems with attention and mood.",
            "The study asked whether habitually short sleep is associated with worse memory.",
            "It also looked at caffeine timing and other habits that can affect sleep.",
            "This summary was written by the editors and not by the study authors.",
            "Read the full paper for exact methods and statistics."]),
        ("Study design", [
            *e("design"),
            design,
            "Sleep was measured with wrist-worn activity trackers and sleep diaries.",
            "Short sleep was defined as fewer than six hours per night on average.",
            "Participants with diagnosed sleep disorders were excluded.",
            "The protocol was registered before data collection began."]),
        ("Participants", [
            population,
            "The average age of participants was reported in the paper.",
            "About a third of participants were shift workers or students with irregular schedules.",
            "Participants were paid a small amount for their time.",
            "Dropout was below 10 percent.",
            "Participants gave written informed consent."]),
        ("Memory testing", [
            "Memory was tested with word-list recall and a picture recognition task.",
            "Tests were taken in the morning, at the same time for every participant.",
            *e("memory"),
            "Attention and reaction time were also measured as secondary outcomes.",
            "Reaction times were slower in short sleepers, but the difference was small.",
            "The authors adjusted for age, education and mood."]),
        ("Caffeine", [
            "Participants recorded every caffeinated drink in their sleep diary.",
            *e("caffeine"),
            "Morning caffeine had no measurable effect on sleep onset.",
            "Energy drinks were counted together with coffee and tea.",
            "Total daily caffeine varied widely between participants.",
            "The authors recommended avoiding caffeine in the late afternoon."]),
        ("Differences between groups", [
            *e("groups"),
            "Older participants showed slightly larger effects than younger ones.",
            "Results were similar for students and working adults.",
            "The study was not designed to compare ethnic groups.",
            "Subgroup results are less certain because the groups are smaller.",
            "The authors called for larger studies of these differences."]),
        ("Other habits", [
            *e("habits"),
            "Evening exercise did not delay sleep onset.",
            "Alcohol shortened deep sleep in the second half of the night.",
            "Napping during the day was linked to later bedtimes.",
            "Weekend catch-up sleep did not fully restore memory scores.",
            "Diet was not measured."]),
        ("Limitations", [
            "The study shows an association and cannot prove that short sleep causes memory problems.",
            "Activity trackers can overestimate sleep time.",
            "Sleep diaries depend on participants' memory and honesty.",
            "Participants who volunteer for sleep studies may differ from the general population.",
            "Some confounders, such as stress at work, were only partly measured.",
            "The authors noted these limitations in the paper."]),
        ("Funding and conflicts of interest", [
            *e("funding"),
            "The funders had no role in the design, analysis or writing of the study.",
            "One author has received speaker fees from a mattress company.",
            "Other authors declared no competing interests.",
            "The data analysis was checked by an independent statistician.",
            "The paper was peer reviewed before publication."]),
        ("What this means for you", [
            "Most adults need seven to nine hours of sleep per night.",
            "A regular bedtime helps more than catching up on weekends.",
            "Keep the bedroom dark, quiet and cool.",
            "Talk to a doctor if you often sleep badly for weeks at a time.",
            "Do not stop taking prescribed medicine without medical advice.",
            "One study rarely settles a question on its own."]),
        ("Data availability", [
            "Anonymized data are available to researchers on request.",
            "The analysis code is published in a public repository.",
            "Questionnaires used in the study are included as supplementary files.",
            "Participant identities are protected and cannot be shared.",
            "Requests are reviewed by the ethics committee.",
            "The full paper is open access."]),
        *extra,
    ]


DOCS["sleep-study-a"] = doc("Summary of Hale et al. (2025), adult sleep cohort", sleep_study(
    dict(design=["S2"], memory=["S1"], caffeine=["S3"], groups=["S4"], funding=["S5"]), "Hale et al. (2025)",
    "The researchers recruited adults through employers and community centres and followed them over time.",
    "Participants were adults aged 25 to 64 living in three cities.",
    [("Follow-up", ["Participants repeated the memory tests once a year.",
                    "Each yearly visit took about two hours.",
                    "Participants who moved away could complete tests online.",
                    "The research team sent reminders before each visit.",
                    "Changes over time were analysed with mixed models.",
                    "A longer follow-up is planned."])]),
    ["S1", "S2", "S3", "S4", "S5"])
DOCS["sleep-study-b"] = doc("Summary of Ruiz and Okafor (2024), student sleep trial", sleep_study(
    dict(design=["R2"], memory=["R1"], caffeine=["R3"], groups=["R4"], habits=["R5"]), "Ruiz and Okafor (2024)",
    "The researchers randomized students to a sleep extension program or to usual habits.",
    "Participants were undergraduate students recruited through campus notices.",
    [("Funding and ethics", ["The study was funded by a university research grant.",
                             "The university ethics board approved the protocol.",
                             "Students could leave the study at any time without penalty.",
                             "Participation did not affect course grades.",
                             "Data were stored on university servers.",
                             "The authors declared no competing interests."])]),
    ["R1", "R2", "R3", "R4", "R5"])

# ---------------------------------------------------------------- product documentation

DOCS["kettle-manual"] = doc("Thermo K2 kettle user manual", [
    ("Safety instructions", [
        "Read all instructions before using the kettle and keep this manual for future reference.",
        "K4",
        "Use the kettle only with the base supplied.",
        "Keep the kettle and its cord out of reach of children under eight years old.",
        "Do not open the lid while the water is boiling.",
        "Unplug the base before cleaning and when the kettle is not in use."]),
    ("Parts", [
        "The kettle consists of the jug, the lid, the removable limescale filter and the power base.",
        "The water window on the side shows the water level.",
        "The control panel on the handle has the power button and the temperature buttons.",
        "The display shows the selected and current temperature.",
        "The base has a cord storage channel underneath.",
        "Spare filters can be ordered from Thermo customer service."]),
    ("Before first use", [
        "Remove all packaging and stickers.",
        "Place the base on a dry, flat surface away from the edge of the counter.",
        "Fill the kettle to the maximum level, boil the water and pour it away.",
        "Repeat this twice to clean the inside.",
        "A slight smell during the first uses is normal.",
        "Do not use the kettle without the filter in place."]),
    ("Filling the kettle", [
        "K1",
        "Fill through the open lid or through the spout.",
        "Too little water can trigger the dry-boil protection.",
        "Too much water can spill out when boiling.",
        "Use fresh cold water each time.",
        "Close the lid firmly before switching on."]),
    ("Boiling and temperature settings", [
        "Press the power button to boil the water.",
        "The temperature buttons select 70, 80, 90 or 100 °C.",
        "70 °C suits green tea and 90 °C suits oolong tea.",
        "The kettle beeps when the selected temperature is reached.",
        "K5",
        "You can stop heating at any time by pressing the power button."]),
    ("Keep-warm function", [
        "K3",
        "Press and hold the 80 °C button for two seconds to turn keep-warm on.",
        "The keep-warm light shows while the function is active.",
        "Lifting the kettle from the base pauses keep-warm.",
        "The kettle uses about 40 watts while keeping water warm.",
        "Keep-warm is not available at 100 °C."]),
    ("Cleaning", [
        "Wipe the outside with a soft, damp cloth.",
        "Do not use abrasive cleaners or scouring pads.",
        "Rinse the limescale filter under the tap.",
        "Dry the base connector before putting the kettle back.",
        "Do not put any part of the kettle in a dishwasher.",
        "Clean the filter once a week."]),
    ("Descaling", [
        "K2",
        "In soft-water areas, descale when you see limescale inside the kettle.",
        "Use a descaler made for kettles, following its instructions.",
        "Alternatively, boil a mixture of water and white vinegar, then let it stand for an hour.",
        "Rinse the kettle several times after descaling.",
        "Limescale makes the kettle slower and noisier."]),
    ("Error codes", [
        "E1 means the temperature sensor has failed; contact customer service.",
        "E2 means the water is too hot to start a new cycle; wait a few minutes.",
        "K6",
        "E4 means the kettle is not seated correctly on the base.",
        "E5 means the supply voltage is too low.",
        "Switch the kettle off and unplug it before trying again."]),
    ("Troubleshooting", [
        "If the kettle does not switch on, check the plug and the socket.",
        "If the kettle switches off before boiling, descale it.",
        "If water leaks from the base, stop using the kettle immediately.",
        "If the display is blank, unplug the base for one minute.",
        "White flakes in the water are limescale and are not harmful.",
        "If the problem continues, contact customer service."]),
    ("Specifications", [
        "Power: 2,200 watts at 230 volts.",
        "Capacity: 1.7 litres.",
        "Cord length: 75 centimetres.",
        "Weight: 1.2 kilograms without water.",
        "Body material: stainless steel with a plastic handle.",
        "Model number: K2-230."]),
    ("Storage and disposal", [
        "Empty the kettle before storing it.",
        "Wind the cord into the storage channel under the base.",
        "Store the kettle in a dry place.",
        "Do not throw the kettle away with household waste.",
        "Take it to an electrical recycling point.",
        "The packaging can be recycled."]),
], ["K1", "K2", "K3", "K4", "K5", "K6"])

DOCS["kettle-support"] = doc("Thermo support article for the K2 kettle", [
    ("About this article", [
        "This article answers common questions about the Thermo K2 kettle.",
        "It is updated by our support team when we see new questions.",
        "For safety information, always follow the user manual.",
        "You can download the manual from the product page.",
        "Questions not answered here can be sent through the support form.",
        "Our support team replies within two working days."]),
    ("Keeping water hot", [
        "T1",
        "Turn the function on from the control panel on the handle.",
        "The function uses little electricity.",
        "If you lift the kettle, the function pauses until you return it.",
        "The function is not available when boiling to 100 °C.",
        "Water kept warm for long periods may taste flat."]),
    ("Error messages", [
        "T2",
        "E1 means a sensor fault. Contact us for a repair.",
        "E2 appears when the water is still too hot. Wait a few minutes.",
        "E4 means the kettle is not seated on the base. Lift it and set it down again.",
        "E5 points to low voltage. Try another socket.",
        "If an error keeps coming back, contact us."]),
    ("Limescale", [
        "T3",
        "Limescale is harmless but makes the kettle slower.",
        "Use a kettle descaler or white vinegar.",
        "Never use bleach to descale.",
        "Rinse well afterwards and boil fresh water once before use.",
        "The filter catches flakes but does not stop limescale from forming."]),
    ("Noise", [
        "Some noise while heating is normal.",
        "Noise increases when limescale builds up.",
        "A clicking sound at the end of boiling is the switch.",
        "A loud rattling noise is not normal. Stop using the kettle and contact us.",
        "Placing the base on a hard surface reduces vibration.",
        "Steam whistling from the lid means it is not fully closed."]),
    ("Accessories and spare parts", [
        "T4",
        "Spare limescale filters are sold in packs of two.",
        "Replacement bases are available if the original is damaged.",
        "Use only genuine Thermo parts.",
        "Check the model number on the base before ordering.",
        "Delivery takes three to five working days."]),
    ("Cleaning tips", [
        "Wipe fingerprints from the stainless steel with a microfibre cloth.",
        "Remove tea stains from the spout with a soft brush.",
        "Do not use a dishwasher for any part.",
        "Rinse the filter weekly.",
        "Dry the kettle after cleaning to prevent water marks.",
        "Avoid sprays near the control panel."]),
    ("Taste and smell", [
        "A plastic smell in the first days usually goes away after a few boils.",
        "If the water tastes metallic, descale the kettle and rinse it well.",
        "Hard water can leave a chalky taste.",
        "Use filtered water if taste is important to you.",
        "Do not leave water standing in the kettle for days.",
        "Contact us if an unusual smell continues."]),
    ("Electrical questions", [
        "The K2 needs a standard 230 volt socket.",
        "Do not use extension cords with high-power appliances if you can avoid it.",
        "If the kettle trips the circuit breaker, stop using it and contact an electrician.",
        "The base should never get hot.",
        "The cord must not hang over the edge of the counter.",
        "Do not use the kettle with travel adapters for other voltages."]),
    ("Temperature questions", [
        "The temperature display may differ by a degree or two from a thermometer.",
        "At high altitude, water boils below 100 °C, so the kettle switches off earlier.",
        "Select 80 °C for most green and white teas.",
        "Select 90 °C for pour-over coffee.",
        "The kettle remembers the last temperature you selected.",
        "The display shows the current temperature while heating."]),
    ("Contacting support", [
        "Use the support form on our website for questions and repairs.",
        "Have the model number and date of purchase ready.",
        "Photos or videos help us understand the problem.",
        "We may ask you to send the kettle in for inspection.",
        "Repairs are shipped back free of charge.",
        "Our support lines are open on weekdays."]),
    ("Recycling", [
        "Old kettles can be recycled at electrical recycling points.",
        "Some shops take back old appliances when you buy a new one.",
        "Remove the filter before recycling.",
        "Packaging is made from recycled cardboard.",
        "Do not burn or bury electrical appliances.",
        "Ask your local council about collection days."]),
], ["T1", "T2", "T3", "T4"])

# ---------------------------------------------------------------- research papers

def paper(ev, title, extra):
    e = lambda key: ev.get(key, [])
    return [
        ("Abstract", [
            f"This paper, {title}, studies retrieval for question answering over small document collections.",
            "Small collections are common in enterprise search and personal research tools.",
            "We compare lexical, dense and combined retrieval under the same conditions.",
            *e("abstract"),
            "We release our code and evaluation data.",
            "Results are reported with confidence intervals."]),
        ("Introduction", [
            "Retrieval-augmented generation depends on finding the right passages.",
            "Most benchmarks use very large collections, which may not reflect everyday use.",
            "Small collections behave differently because each document matters more.",
            "Practitioners often choose retrieval methods based on benchmarks that do not match their data.",
            "We ask whether the advice from large benchmarks holds at small scale.",
            "Our experiments focus on recall at 10, which matters most for later reranking."]),
        ("Related work", [
            "BM25 remains a strong baseline for keyword-heavy queries.",
            "Dense retrievers learn semantic similarity from large training sets.",
            "Hybrid methods combine scores or ranks from several retrievers.",
            "Cross-encoders score each query and passage pair jointly, at higher cost.",
            "Prior studies disagree on when hybrid methods help.",
            "Few studies report latency alongside quality."]),
        ("Data", [
            *e("data"),
            "Each question set has between 200 and 2,000 documents.",
            "Questions were written by domain experts who did not see the retrieval results.",
            "Relevance labels were checked by a second annotator.",
            "Inter-annotator agreement was high.",
            "We removed questions whose answers were not in the collection."]),
        ("Methods", [
            "BM25 used standard parameters without tuning.",
            "The dense retriever was a publicly available sentence embedding model.",
            *e("methods"),
            "Weighted score averaging was tested as an alternative fusion method.",
            "All methods retrieved the top 100 passages before evaluation.",
            "Experiments ran on a single machine without a GPU."]),
        ("Results", [
            *e("results"),
            "Gains were largest for questions with rare names and codes.",
            "Dense retrieval did better on paraphrased questions.",
            "MRR followed the same pattern as recall.",
            "Differences were smaller on the largest question sets.",
            "Full results per question set are in the appendix."]),
        ("Cost and latency", [
            "BM25 answered a query in under 5 milliseconds.",
            "Dense retrieval took about 30 milliseconds per query, mostly spent embedding the query.",
            *e("latency"),
            "Fusion itself added less than 1 millisecond.",
            "Index building took minutes, not hours, for every collection.",
            "Memory use stayed under 2 GB."]),
        ("Error analysis", [
            "Most failures came from questions that used different words from the answer passage.",
            "Some failures came from tables that lost their structure during text extraction.",
            "Long documents split into many chunks were harder to retrieve.",
            "Duplicate passages wasted retrieval slots.",
            "A few labels were wrong and were corrected in the released data.",
            "We list representative failures in the appendix."]),
        ("Limitations", [
            "Our question sets are small, which limits statistical power.",
            "We tested one dense model; others may behave differently.",
            "We did not test fine-tuned retrievers.",
            "Our results may not hold for very long documents.",
            "Annotators came from a small number of institutions.",
            "We did not evaluate the generated answers."]),
        ("Conclusion", [
            "Retrieval choices for small collections deserve their own evaluation.",
            "Practitioners should test methods on their own data when possible.",
            "We hope our released data helps others do so.",
            "Future work will study more languages and models.",
            "We also plan to measure answer quality.",
            "Code and data are available online."]),
        *extra,
    ]


DOCS["paper-hybrid"] = doc("Lin and Mendoza (2025), Hybrid retrieval for small corpora", paper(
    dict(data=["P2"], methods=["P3"], results=["P1"], latency=["P4"]),
    "Hybrid retrieval for small corpora",
    [("Appendix: hyperparameters", ["BM25 used k1 equal to 1.2 and b equal to 0.75.",
                                    "Passages were 200 words long with no overlap.",
                                    "Queries longer than 64 words were truncated.",
                                    "The dense model used mean pooling.",
                                    "Random seeds are listed in the released code.",
                                    "All runs were repeated three times."])]),
    ["P1", "P2", "P3", "P4"])
DOCS["paper-dense"] = doc("Ortiz (2024), Dense retrieval is enough", paper(
    dict(data=["D2"], methods=["D3"], results=["D1"]),
    "Dense retrieval is enough",
    [("Appendix: model details", ["The dense model has 110 million parameters.",
                                  "Embeddings have 768 dimensions.",
                                  "Passages were truncated at 256 tokens.",
                                  "We used cosine similarity for scoring.",
                                  "Indexes were built with an exact nearest-neighbour search.",
                                  "Training data for the model is described in its model card."])]),
    ["D1", "D2", "D3"])

# ---------------------------------------------------------------- company policies

def leave_policy(ev, effective, accrual, extra):
    e = lambda key: ev.get(key, [])
    return [
        ("Purpose", [
            "This policy sets out the paid and unpaid leave available to Kestrel Labs employees.",
            f"It is effective {effective}.",
            "It applies to all regular employees in every office.",
            "Contractors and interns follow the terms in their own agreements.",
            "Where the law gives employees more generous leave, the law applies.",
            "Questions about this policy should go to People Operations.", *e("purpose")]),
        ("Definitions", [
            "A working day is a weekday that is not a public holiday.",
            "A calendar day is any day, including weekends and holidays.",
            "The leave year runs from 1 January to 31 December.",
            "Your manager is the person you report to in the HR system.",
            "Full pay means your regular base salary, excluding bonuses and overtime.",
            "Part-time employees receive leave in proportion to their hours."]),
        ("Vacation leave", [
            *e("vacation"),
            accrual,
            "New employees can use vacation leave after three months of service.",
            "Vacation leave is taken in whole or half days.",
            "Managers should approve vacation unless business needs make it impossible.",
            "Vacation leave cannot be taken in advance of accrual without approval."]),
        ("Carrying over and paying out leave", [
            *e("carry"),
            "Days above the carry-over limit are forfeited on 31 December.",
            "Carried-over days must be used by 31 March.",
            "Unused vacation leave is paid out when employment ends.",
            "Leave cannot be exchanged for cash while employed.",
            "Employees on long-term leave keep their carried-over days until they return."]),
        ("Sick leave", [
            "Employees receive 10 days of paid sick leave per year.",
            "Sick leave does not carry over to the next year.",
            "A medical certificate is needed for absences of more than two consecutive working days.",
            "Report sickness to your manager before your normal start time.",
            "Sick leave can be used to care for a sick child or partner.",
            "Long-term illness is handled under the disability benefit plan."]),
        ("Parental leave", [
            *e("parental"),
            "Parental leave is available to all parents, including adoptive parents.",
            "Leave can start up to two weeks before the expected date of birth or placement.",
            "Employees on parental leave keep their benefits.",
            "Parents may return to work part-time for up to three months after parental leave.",
            "Additional unpaid parental leave can be requested."]),
        ("Bereavement leave", [
            "Employees receive up to five working days of paid leave when an immediate family member dies.",
            "Up to two days are available for the death of another relative.",
            "Managers may approve additional time where travel is needed.",
            "No documentation is needed for bereavement leave.",
            "Bereavement leave does not reduce vacation leave.",
            "Talk to People Operations about support services."]),
        ("Public holidays", [
            "Kestrel Labs observes the public holidays of the country where you work.",
            "The office calendar lists the holidays each year.",
            "Employees who must work on a public holiday receive a replacement day.",
            "Holidays that fall during vacation leave are not counted as vacation.",
            "Floating holidays are not offered.",
            "Offices may close between Christmas and New Year at the company's discretion."]),
        ("Requesting leave", [
            *e("request"),
            "Submit requests in the HR system.",
            "Managers respond within three working days.",
            "Urgent requests can be approved by the manager's manager if your manager is away.",
            "Sick and bereavement leave can be reported on the day.",
            "Cancelling approved leave also goes through the HR system."]),
        ("Unpaid leave", [
            "Employees can request up to three months of unpaid leave for personal reasons.",
            "Unpaid leave needs approval from the department head.",
            "Benefits may be paused during unpaid leave.",
            "Vacation leave does not accrue during unpaid leave.",
            "Employees return to the same or a similar role.",
            "Requests should be made at least one month in advance."]),
        ("Records and review", [
            "Leave balances are shown in the HR system.",
            "Errors in leave balances should be reported to People Operations.",
            "Leave records are kept for six years.",
            "This policy is reviewed every two years.",
            *e("records"),
            "Managers must apply this policy consistently."]),
        *extra,
    ]


DOCS["leave-2025"] = doc("Kestrel Labs leave policy, effective 1 January 2025", leave_policy(
    dict(vacation=["E1"], carry=["E2"], parental=["E3"], request=["E4"]), "1 January 2025",
    "Vacation leave accrues monthly through the year.",
    [("Leave during notice period", ["Employees who resign may use accrued vacation during their notice period.",
                                     "Managers can ask employees to postpone leave to finish a handover.",
                                     "Leave balances are settled in the final payslip.",
                                     "Sick leave rules continue to apply during notice.",
                                     "Parental leave rights are not affected by notice.",
                                     "Ask People Operations for your final balance."])]),
    ["E1", "E2", "E3", "E4"])
DOCS["leave-2026"] = doc("Kestrel Labs leave policy, effective 1 March 2026", leave_policy(
    dict(vacation=["G1"], carry=["G2"], parental=["G3"], request=["G4"], records=["G5"]), "1 March 2026",
    "Vacation leave accrues monthly through the year, and accrual changes start from the effective date.",
    [("What changed in this version", ["This version updates vacation and parental leave.",
                                       "Sick leave, bereavement leave and holidays are unchanged.",
                                       "Balances earned before the effective date are kept.",
                                       "Parental leave that started before the effective date may be extended.",
                                       "Managers received training on the changes.",
                                       "The HR system was updated on the effective date."])]),
    ["G1", "G2", "G3", "G4", "G5"])

# ---------------------------------------------------------------- reference appendices
# Real documents end in directories, references and tables. These make each source long enough
# (12 or more chunks) and add lexical near-misses. None of them answers a benchmark question.

def listing(heading, items, limit=900):
    """Split items into sections of at most `limit` characters, so each one fills about one chunk."""
    sections, current = [], []
    for item in items:
        if current and len("\n- ".join(current + [item])) + len(heading) + 20 > limit:
            sections.append(current)
            current = []
        current.append(item)
    sections.append(current)
    return "".join(f"## {heading}{'' if i == 0 else f' (part {i + 1})'}\n\n" + "\n".join(f"- {s}" for s in items) + "\n\n"
                   for i, items in enumerate(sections)).rstrip() + "\n"


CITIES = ["Quezon City", "Makati", "Pasig", "Taguig", "Manila", "Caloocan", "Antipolo", "Baguio", "Dagupan",
          "Angeles", "Batangas", "Lucena", "Naga", "Legazpi", "Iloilo", "Bacolod", "Dumaguete", "Tacloban",
          "Tagbilaran", "Cagayan de Oro", "Iligan", "General Santos", "Zamboanga", "Butuan", "Puerto Princesa"]
STREETS = ["Rizal Avenue", "Mabini Street", "Bonifacio Drive", "Luna Street", "Del Pilar Road", "Quezon Boulevard"]
SURNAMES = ["Abad", "Bautista", "Chen", "Dimaculangan", "Evans", "Fischer", "Garcia", "Haddad", "Ito", "Jansen",
            "Kowalski", "Lopez", "Mwangi", "Nakamura", "Osei", "Patel", "Quinn", "Reyes", "Santos", "Tan"]


def branches(store, cur_phone):
    return listing("Branch directory", [
        f"{store} {city}: {10 + 7 * i} {STREETS[i % 6]}, {city}. Phone {cur_phone}-{4100 + 37 * i}. "
        f"Branch code {store[:2].upper()}{100 + i}." for i, city in enumerate(CITIES)])


def references(topics, journals):
    items = []
    for i, topic in enumerate(topics):
        a, b = SURNAMES[i % 20], SURNAMES[(i * 7 + 3) % 20]
        items.append(f"{a}, {chr(65 + i % 26)}. and {b}, {chr(66 + i % 25)}. ({2010 + i % 15}). {topic}. "
                     f"{journals[i % len(journals)]}, {10 + i}({1 + i % 4}), {100 + 13 * i}-{112 + 13 * i}.")
    return listing("References", items)


SLEEP_TOPICS = [f"{a} {b}" for a in ("Sleep duration and", "Short sleep and", "Sleep timing and", "Insomnia symptoms and",
                                     "Shift work and", "Sleep quality and", "Napping and")
                for b in ("working memory in adults", "academic performance", "attention lapses", "mood regulation",
                          "reaction time", "daytime sleepiness", "long-term health outcomes")]
RETRIEVAL_TOPICS = [f"{a} {b}" for a in ("Sparse retrieval for", "Dense passage retrieval for", "Learned sparse models for",
                                         "Query expansion for", "Rank fusion methods for", "Late interaction models for",
                                         "Passage chunking strategies for")
                    for b in ("open-domain question answering", "enterprise search", "legal documents",
                              "biomedical literature", "conversational search", "product search", "scientific claims")]

NIMBUS_VARS = [("NIMBUS_DATA_DIR", "path of the data directory"), ("NIMBUS_LOG_LEVEL", "minimum level written to the log"),
               ("NIMBUS_MAX_MEMORY", "memory ceiling for caches, in megabytes"), ("NIMBUS_BIND", "network interface to bind"),
               ("NIMBUS_COMPACTION_THREADS", "number of background compaction threads"),
               ("NIMBUS_WAL_SYNC", "when the write log is flushed to disk: always, batch or off"),
               ("NIMBUS_SLOW_QUERY_MS", "threshold for the slow query log"),
               ("NIMBUS_AUDIT", "set to on to enable the audit log"), ("NIMBUS_REPLICA_OF", "address of the primary to follow"),
               ("NIMBUS_READ_ONLY", "start the server in read-only mode"),
               ("NIMBUS_METRICS", "set to off to disable the metrics endpoint"),
               ("NIMBUS_KEYSPACE_DEFAULT", "keyspace used when a client does not choose one"),
               ("NIMBUS_TX_TIMEOUT", "seconds before an open transaction is aborted"),
               ("NIMBUS_STATS_SAMPLE", "rows sampled when refreshing planner statistics"),
               ("NIMBUS_TIMEZONE", "time zone used in log timestamps"),
               ("NIMBUS_INDEX_BUILD_THREADS", "threads used to build indexes"),
               ("NIMBUS_COMPRESSION", "compression for stored values: none, lz4 or zstd"),
               ("NIMBUS_ADMIN_SOCKET", "path of the local administrative socket"),
               ("NIMBUS_SYSLOG", "set to on to copy log lines to syslog"),
               ("NIMBUS_PASSWORD_MIN", "minimum password length for new users")]
NIMBUS_COMMANDS = [("nimbus init", "creates an empty data directory"), ("nimbus start", "starts the server"),
                   ("nimbus stop", "stops the server after finishing open requests"),
                   ("nimbus status", "prints uptime, version and replication state"),
                   ("nimbus promote", "turns a replica into a primary"),
                   ("nimbus compact", "runs compaction immediately"), ("nimbus users", "lists users and their roles"),
                   ("nimbus grant", "gives a role to a user"), ("nimbus revoke", "removes a role from a user"),
                   ("nimbus keyspaces", "lists keyspaces and their sizes"), ("nimbus diagnose", "collects logs and settings for support"),
                   ("nimbus import", "loads data from a JSON lines file"), ("nimbus export", "writes a keyspace to a JSON lines file"),
                   ("nimbus explain", "shows the plan for a query"), ("nimbus verify", "checks data files for corruption"),
                   ("nimbus rotate-logs", "starts a new log file immediately"), ("nimbus version", "prints the version")]
NIMBUS_ERRORS = [(f"NDB-{1000 + 11 * i}", text) for i, text in enumerate([
    "the key is longer than the limit", "the value is larger than the limit", "the transaction changed too many keys",
    "the keyspace does not exist", "the user lacks the required role", "the password is wrong",
    "the certificate has expired", "the server is in read-only mode", "the write log is full",
    "the disk is full", "the query timed out", "the transaction was aborted after a conflict",
    "the index is still being built", "the replica is too far behind", "the request was cancelled by the client",
    "the configuration file could not be parsed", "the data directory is locked by another process",
    "a snapshot is already running", "the restore source is not a valid snapshot", "the statement is not valid"])]
CHANGELOG = [f"Fixed {issue} in {area}." for area in ("the query planner", "replication", "the admin tool",
                                                       "compaction", "the import tool", "audit logging", "index builds")
             for issue in ("a memory leak", "a rare crash on shutdown", "wrong error messages", "slow startup",
                           "a race condition")]
COURSES = [f"{dept} {100 + 10 * i + j}: {title}, 3 units" for i, (dept, titles) in enumerate([
    ("ENG", ["Academic Writing", "World Literature", "Technical Communication", "Public Speaking", "Creative Writing"]),
    ("MATH", ["College Algebra", "Calculus I", "Statistics", "Discrete Mathematics", "Linear Algebra"]),
    ("BIO", ["General Biology", "Ecology", "Genetics", "Microbiology", "Human Anatomy"]),
    ("CS", ["Programming Fundamentals", "Data Structures", "Databases", "Computer Networks", "Software Engineering"]),
    ("HIST", ["Philippine History", "Asian Civilizations", "Modern World History", "History of Science", "Public History"]),
    ("ECON", ["Principles of Economics", "Microeconomics", "Macroeconomics", "Development Economics", "Econometrics"]),
    ("PSY", ["General Psychology", "Developmental Psychology", "Social Psychology", "Research Methods", "Cognitive Psychology"]),
    ("ART", ["Drawing", "Art Appreciation", "Photography", "Graphic Design", "Art History"])]) for j, title in enumerate(titles)]
OFFICES = [f"{office}: {building}, room {100 + 7 * i}, local {2200 + i}." for i, (office, building) in enumerate([
    ("Registrar", "Administration Building"), ("Cashier", "Administration Building"),
    ("Scholarship Office", "Student Center"), ("International Office", "Student Center"),
    ("Student Affairs", "Student Center"), ("Guidance and Counselling", "Student Center"),
    ("Campus Clinic", "Student Center"), ("Library Circulation Desk", "Library"),
    ("IT Help Desk", "Library"), ("Security Office", "Main Gate"), ("Housing Office", "Residence Hall A"),
    ("Career Services", "Student Center"), ("Alumni Relations", "Administration Building"),
    ("Office of the Dean of Arts and Sciences", "Arts Building"), ("Office of the Dean of Engineering", "Engineering Building"),
    ("Office of the Dean of Business", "Business Building"), ("Research Office", "Library"),
    ("Sports Office", "Gymnasium"), ("Chapel Office", "Chapel"), ("Procurement", "Administration Building")])]
HOLIDAYS = [("1 January", "New Year's Day"), ("9 April", "Day of Valor"), ("Maundy Thursday", "Holy Week"),
            ("Good Friday", "Holy Week"), ("1 May", "Labour Day"), ("12 June", "Independence Day"),
            ("21 August", "Ninoy Aquino Day"), ("last Monday of August", "National Heroes Day"),
            ("1 November", "All Saints' Day"), ("30 November", "Bonifacio Day"), ("8 December", "Feast of the Immaculate Conception"),
            ("25 December", "Christmas Day"), ("30 December", "Rizal Day"), ("31 December", "Last day of the year")]
OFFICES_KESTREL = ["Manila", "Cebu", "Davao", "Iloilo"]
TEAS = [f"{tea}: {temp} °C, steep {mins} minutes." for tea, temp, mins in [
    ("Sencha", 70, 1), ("Gyokuro", 60, 2), ("Matcha", 75, 1), ("Jasmine green tea", 80, 3), ("White peony", 85, 4),
    ("Silver needle", 80, 5), ("Tieguanyin oolong", 90, 3), ("Da hong pao", 95, 3), ("Darjeeling", 90, 3),
    ("Assam", 100, 4), ("Ceylon", 100, 4), ("Earl Grey", 100, 4), ("Pu-erh", 100, 4), ("Rooibos", 100, 6),
    ("Chamomile", 100, 5), ("Peppermint", 100, 5), ("Lemongrass and ginger", 100, 6), ("Instant coffee", 90, 0),
    ("Pour-over coffee", 92, 4), ("French press coffee", 94, 4), ("Hot chocolate", 80, 0), ("Instant noodles", 100, 3)]]
KETTLE_PARTS = [f"Part {code}: {name}." for code, name in [
    ("K2-01", "stainless steel jug"), ("K2-02", "hinged lid with seal"), ("K2-03", "limescale filter"),
    ("K2-04", "power base, 230 volts"), ("K2-05", "lid release button"), ("K2-06", "handle with control panel"),
    ("K2-07", "temperature sensor"), ("K2-08", "heating element plate"), ("K2-09", "base connector"),
    ("K2-10", "cord storage clip"), ("K2-11", "water level window"), ("K2-12", "display module"),
    ("K2-13", "anti-slip feet, set of four"), ("K2-14", "lid seal, set of two"), ("K2-15", "filter, pack of two"),
    ("K2-16", "power cord, 75 centimetres"), ("K2-17", "spout cover"), ("K2-18", "travel case")]]
SUPPORT_COUNTRIES = [f"{country}: {phone}, {hours}." for country, phone, hours in [
    ("Philippines", "02 8555 0101", "weekdays 8:00 to 18:00"), ("Singapore", "6555 0102", "weekdays 9:00 to 18:00"),
    ("Malaysia", "03 5555 0103", "weekdays 9:00 to 18:00"), ("Indonesia", "021 5550 104", "weekdays 8:00 to 17:00"),
    ("Thailand", "02 555 0105", "weekdays 9:00 to 18:00"), ("Vietnam", "028 5555 0106", "weekdays 8:00 to 17:00"),
    ("Australia", "1800 555 107", "weekdays 8:00 to 20:00"), ("New Zealand", "0800 555 108", "weekdays 8:00 to 20:00"),
    ("United Kingdom", "0800 555 0109", "weekdays 9:00 to 17:30"), ("Ireland", "1800 555 110", "weekdays 9:00 to 17:30"),
    ("Germany", "0800 555 0111", "weekdays 8:00 to 18:00"), ("France", "0800 555 112", "weekdays 9:00 to 18:00"),
    ("Spain", "900 555 113", "weekdays 9:00 to 18:00"), ("Italy", "800 555 114", "weekdays 9:00 to 18:00"),
    ("Netherlands", "0800 555 0115", "weekdays 9:00 to 17:00"), ("Sweden", "020 555 116", "weekdays 9:00 to 17:00"),
    ("Canada", "1 800 555 0117", "weekdays 8:00 to 20:00"), ("United States", "1 800 555 0118", "weekdays 8:00 to 20:00"),
    ("Japan", "0120 555 119", "weekdays 9:00 to 18:00"), ("South Korea", "080 555 0120", "weekdays 9:00 to 18:00")]]
GROCERS = [f"{name}: {stores} stores, founded {year}, headquarters in {city}." for name, stores, year, city in [
    ("Palm Basket", 74, 2004, "Cebu City"), ("Island Fresh", 31, 2011, "Iloilo"), ("Mindanao Mart", 52, 1995, "Davao"),
    ("Good Harvest", 19, 2016, "Bacolod"), ("Coastline Grocers", 27, 2009, "Tacloban"), ("Sunrise Supermarket", 88, 1987, "Manila"),
    ("Bayside Foods", 14, 2018, "Dumaguete"), ("Valley Market", 23, 2002, "Cagayan de Oro"), ("Metro Pantry", 61, 1999, "Pasig"),
    ("Hometown Grocery", 36, 2006, "Tagbilaran"), ("Fresh Lane", 12, 2020, "Iligan"), ("Daily Needs", 45, 2001, "General Santos"),
    ("Harbor Market", 17, 2013, "Zamboanga"), ("Golden Grain", 29, 1992, "Butuan")]]
ORCHID_STORES = [f"Orchid Foods {city}: opened {2000 + (3 * i) % 25}, {800 + 45 * i} square metres." for i, city in enumerate(
    ["Mandaue", "Lapu-Lapu", "Talisay", "Toledo", "Danao", "Carcar", "Bogo", "Tagbilaran", "Dumaguete", "Iloilo City",
     "Roxas", "Kalibo", "Bacolod City", "Silay", "Ormoc", "Tacloban City", "Surigao", "Butuan City", "Cagayan de Oro City",
     "Iligan City", "Ozamiz", "Dipolog", "Pagadian", "Zamboanga City", "Koronadal", "Tagum", "Panabo", "Digos", "Mati",
     "Kidapawan"])]
HEADLINES = [f"{who} {what}" for who in ("Palm Basket", "Sunrise Supermarket", "Metro Pantry", "Island Fresh", "Mindanao Mart")
             for what in ("reports higher first-half sales", "names new chief financial officer",
                          "expands delivery to three new cities", "invests in cold storage",
                          "faces questions over supplier payments")]

REVISION_NOTES = ["editorial changes throughout", "clarified wording in the introduction", "updated contact details",
                  "reorganized sections for easier reading", "added examples", "corrected typographical errors",
                  "updated references to other documents", "aligned terms with the glossary", "removed outdated screenshots",
                  "reviewed by the legal team with no changes", "added an accessibility statement", "updated the table of contents"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def revisions(n=40):
    """A revision history. Notes never mention values, so no entry answers a question."""
    return listing("Revision history", [f"Revision {1 + i // 6}.{i % 6}, {1 + (5 * i) % 28} {MONTHS[i % 12]} {2015 + i // 6}: "
                                        f"{REVISION_NOTES[(7 * i) % len(REVISION_NOTES)]}." for i in range(n)])


FIRST = ["Ana", "Ben", "Carla", "Dev", "Elena", "Femi", "Gus", "Hana", "Ivan", "Joy", "Kai", "Lea"]
CONTRIBUTORS = [f"{FIRST[i % 12]} {SURNAMES[(3 * i) % 20]}" for i in range(100)]
WORKLOADS = [f"Workload {chr(65 + i)} ({desc}): {old * 1000:,} operations per second before, {new * 1000:,} after."
             for i, (desc, old, new) in enumerate([
                 ("90 percent reads", 33, 41), ("50 percent reads", 21, 27), ("write heavy", 12, 16), ("range scans", 8, 10),
                 ("small values", 40, 52), ("large values", 3, 4), ("bulk import", 55, 71), ("secondary index lookups", 18, 23),
                 ("time series inserts", 26, 35), ("mixed transactions", 9, 12), ("document updates", 14, 19),
                 ("counter increments", 37, 49)])]
GLOSSARY = [f"{term}: {meaning}." for term, meaning in [
    ("Basket size", "average value of one customer purchase"), ("Like-for-like sales", "sales from stores open for a full year"),
    ("Gross margin", "sales minus cost of goods, as a share of sales"), ("Shrinkage", "stock lost to damage, waste or theft"),
    ("Private label", "products sold under the retailer's own brand"), ("Distribution centre", "warehouse that supplies stores"),
    ("Footfall", "number of customers entering a store"), ("Fresh share", "fresh food as a share of sales"),
    ("Cold chain", "temperature-controlled storage and transport"), ("Category", "a group of related products"),
    ("Planogram", "a diagram of where products sit on shelves"), ("Replenishment", "restocking shelves from the stockroom"),
    ("Markdown", "a price reduction on slow-moving or expiring stock"), ("Supplier fill rate", "share of ordered items delivered")]]
MARKETS = [f"{g.split(':')[0]} shares {'rose' if i % 2 else 'fell'} {1 + i % 4}.{i % 10} percent on Thursday."
           for i, g in enumerate(GROCERS)]
SCHOLARSHIPS = [f"{name} scholarship: for {who}; apply through the scholarship office." for name, who in [
    ("Academic Excellence", "students with high entrance examination scores"), ("Lakeview Grant", "students with financial need"),
    ("Athletic", "members of varsity teams"), ("Arts", "students in the performing and visual arts"),
    ("Employee Dependent", "children of college employees"), ("Sibling", "younger siblings of current students"),
    ("Community Leader", "students active in community service"), ("Science and Technology", "students in science programs"),
    ("Indigenous Peoples", "students from indigenous communities"), ("Alumni Legacy", "children of alumni"),
    ("Province", "students from partner provinces"), ("Teacher Education", "students in the teacher education program")]]
RETAILERS = [f"{city}: Thermo authorized retailer at {['Home Center', 'Kitchen Plus', 'Appliance World'][i % 3]}, "
             f"{10 + 7 * i} {STREETS[i % 6]}." for i, city in enumerate(CITIES)]
LEAVE_CODES = [f"{code}: {name}, {who}." for code, name, who in [
    ("VL", "vacation leave", "approved by your manager"), ("SL", "sick leave", "reported to your manager"),
    ("PL", "parental leave", "approved by People Operations"), ("BL", "bereavement leave", "reported to your manager"),
    ("UL", "unpaid leave", "approved by the department head"), ("HL", "replacement day for holiday work", "approved by your manager"),
    ("TL", "training leave", "approved by the learning team"), ("JL", "jury or court duty", "approved by People Operations"),
    ("ML", "military reserve duty", "approved by People Operations"), ("CL", "community volunteering day", "approved by your manager"),
    ("EL", "emergency leave", "approved by your manager on the day"), ("WFH", "remote work, not leave", "recorded for attendance")]]

APPENDIX = {
    "aster-policy": [branches("Aster Outfitters", "02")],
    "aster-mirror": [branches("Aster Outfitters", "02")],
    "birch-policy": [branches("Birch Supply", "032")],
    "mabuhay-mart": [branches("Mabuhay Mart", "082")],
    "tindahan-dalisay": [listing("Mga sangay", [
        f"Tindahang Dalisay {city}: {10 + 7 * i} {STREETS[i % 6]}, {city}. Telepono 02-{4100 + 37 * i}. Code TD{100 + i}."
        for i, city in enumerate(CITIES)])],
    "nimbus-docs": [revisions(30), listing("Configuration reference", [f"{k}: {v}." for k, v in NIMBUS_VARS]),
                    listing("Command reference", [f"{k} {v}." for k, v in NIMBUS_COMMANDS]),
                    listing("Error reference", [f"{k}: {v}." for k, v in NIMBUS_ERRORS])],
    "nimbus-blog": [listing("Full changelog", CHANGELOG), listing("Benchmark results", WORKLOADS), listing("Contributors", CONTRIBUTORS)],
    "orchid-report": [listing("Glossary", GLOSSARY), revisions(30), listing("Store list", ORCHID_STORES), listing("Regional grocers", GROCERS)],
    "orchid-news": [listing("Markets roundup", MARKETS), listing("More from Business Daily", [f"{h}." for h in HEADLINES[::-1]]), listing("Regional grocers at a glance", GROCERS), listing("Related coverage", HEADLINES)],
    "lakeview-handbook": [listing("Office directory", OFFICES), listing("Scholarships", SCHOLARSHIPS), listing("General education courses", COURSES)],
    "lakeview-faq": [listing("Scholarships", SCHOLARSHIPS), revisions(30), listing("Office directory", OFFICES), listing("General education courses", COURSES[:20])],
    "sleep-study-a": [revisions(24), references(SLEEP_TOPICS[:35], ["Journal of Sleep Research", "Sleep Medicine", "Chronobiology Letters"])],
    "sleep-study-b": [revisions(24), references(SLEEP_TOPICS[14:], ["Sleep Health", "Journal of Adolescent Health", "Memory Studies"])],
    "kettle-manual": [listing("Authorized retailers", RETAILERS), listing("Spare parts", KETTLE_PARTS), listing("Temperature guide", TEAS),
                      listing("Customer service by country", SUPPORT_COUNTRIES)],
    "kettle-support": [listing("Authorized retailers", RETAILERS), revisions(30), listing("Customer service by country", SUPPORT_COUNTRIES), listing("Temperature guide", TEAS),
                       listing("Spare parts", KETTLE_PARTS)],
    "paper-hybrid": [references(RETRIEVAL_TOPICS, ["Information Retrieval Journal", "Transactions on Search", "Findings of NLP"])],
    "paper-dense": [references(RETRIEVAL_TOPICS[7:], ["Information Retrieval Journal", "Journal of Machine Learning Methods"])],
    "leave-2025": [listing("Leave codes", LEAVE_CODES), revisions(40), *[listing(f"Public holidays, {office} office", [f"{d}: {n}." for d, n in HOLIDAYS]) for office in OFFICES_KESTREL]],
    "leave-2026": [listing("Leave codes", LEAVE_CODES), revisions(48), *[listing(f"Public holidays, {office} office", [f"{d}: {n}." for d, n in HOLIDAYS]) for office in OFFICES_KESTREL]],
}
for name, extra in APPENDIX.items():
    DOCS[name] += "\n" + "\n".join(extra)

# ---------------------------------------------------------------- write

assert set(DOCS) == {d["id"] for d in v1_corpus["documents"]}
(OUT / "docs").mkdir(parents=True, exist_ok=True)
for name, text in DOCS.items():
    (OUT / "docs" / f"{name}.md").write_text(text, encoding="utf-8")

# Sentences the long documents added that also answer a question, found in review: they belong in the gold set.
EXTRA_EVIDENCE = {"cp-04": [{"source": "leave-2026", "quote": "It is effective 1 March 2026."}]}
meta = {d["id"]: d for d in v1_corpus["documents"]}
corpus = {"version": "v2", "documents": [
    {k: meta[i][k] for k in ("id", "title", "domain", "language")} | {"file": f"docs/{i}.md"} for i in DOCS]}
owner = {p["id"]: d["id"] for d in v1_corpus["documents"] for p in d["passages"]}
cases = []
for case in v1_cases:
    c = dict(case)
    c["expected_evidence"] = [{"source": owner[p], "quote": TEXT[p]} for p in case["expected_evidence"]]
    c["expected_evidence"] += EXTRA_EVIDENCE.get(c["id"], [])
    cases.append(c)
(OUT / "corpus.json").write_text(json.dumps(corpus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
(OUT / "cases.json").write_text(json.dumps({"version": "v2", "cases": cases}, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
print(len(DOCS), "documents,", len(cases), "cases,", sum(len(t) for t in DOCS.values()), "characters")
