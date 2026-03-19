"""CamerJob Watch — Flask app with sqlite3 (no ORM needed)"""
from flask import Flask, render_template, request, jsonify, send_file, send_from_directory
import sqlite3, threading, io, json, re, os
from datetime import datetime, timedelta, timezone

def now_utc():
    return datetime.now(timezone.utc)

def now_iso():
    return now_utc().isoformat()

def now_fmt(fmt):
    return now_utc().strftime(fmt)

app = Flask(__name__)
# Sur Render : utiliser /data si disponible (disque persistant), sinon local
_data_dir = '/data' if os.path.isdir('/data') else os.path.dirname(__file__)
DB = os.path.join(_data_dir, 'camerajob.db')

# ─── DB helpers ───────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, url TEXT NOT NULL,
        source_type TEXT DEFAULT 'emploi', is_active INTEGER DEFAULT 1,
        scrape_freq INTEGER DEFAULT 60, last_scraped TEXT,
        total_found INTEGER DEFAULT 0, created_at TEXT, notes TEXT
    );
    CREATE TABLE IF NOT EXISTS offers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        offer_type TEXT DEFAULT 'emploi', title TEXT NOT NULL,
        organization TEXT, location TEXT DEFAULT 'Cameroun',
        description TEXT, sector TEXT, contract_type TEXT,
        salary TEXT, deadline TEXT, posted_date TEXT, url TEXT,
        source_name TEXT, source_id INTEGER, is_active INTEGER DEFAULT 1,
        is_favorite INTEGER DEFAULT 0, tags TEXT,
        scraped_at TEXT, reference TEXT, budget TEXT, authority TEXT
    );
    CREATE TABLE IF NOT EXISTS scrape_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_id INTEGER, source_name TEXT, status TEXT,
        found INTEGER DEFAULT 0, new_items INTEGER DEFAULT 0,
        message TEXT, started_at TEXT, ended_at TEXT
    );
    ''')
    conn.commit()
    # Seed if empty
    if c.execute('SELECT COUNT(*) FROM sources').fetchone()[0] == 0:
        seed(conn)
    conn.close()

def seed(conn):
    now = now_iso()
    sources = [
        ('Emploi Cameroun','https://www.emploi.cm/offres-emploi','emploi',60,'Principal site emploi camerounais'),
        ('CamJob','https://www.camjob.net/jobs','emploi',120,'Plateforme emploi locale'),
        ('LinkedIn Cameroun','https://www.linkedin.com/jobs/search/?location=Cameroun','emploi',180,'Offres LinkedIn Cameroun'),
        ('ReliefWeb Cameroun','https://reliefweb.int/jobs/cmr','emploi',240,'ONG et humanitaire'),
        ('Optionfinance','https://www.optionfinance.net/emploi/','emploi',120,'Finance et banque'),
        ('ARMP','https://www.armp.cm','appel_offre',60,'Marchés publics officiels'),
        ('Journal Marchés Publics','https://www.journaldesmarchespublics.com','appel_offre',120,'Multi-secteurs'),
        ('Banque Mondiale','https://projects.worldbank.org/en/projects-operations/procurement?countrycode_exact=CM','appel_offre',360,'BM Cameroun'),
    ]
    conn.executemany('INSERT INTO sources(name,url,source_type,scrape_freq,notes,created_at) VALUES(?,?,?,?,?,?)',
                     [(n,u,t,f,notes,now) for n,u,t,f,notes in sources])
    offers = [
        ('emploi','Ingénieur Développeur Full Stack React/Node.js','Orange Cameroun','Douala','Informatique & Tech','CDI','300 000 - 500 000 FCFA/mois','31/03/2025','Orange Cameroun recrute un développeur Full Stack maîtrisant React, Node.js et PostgreSQL.','https://emploi.cm','Emploi Cameroun','01/03/2025','','',''),
        ('emploi','Médecin Généraliste — Zone Rurale','Médecins Sans Frontières','Maroua','Santé','CDD 12 mois','USD 2 200/mois','20/03/2025','MSF recrute un médecin généraliste pour son projet dans la région de l\'Extrême-Nord.','https://reliefweb.int','ReliefWeb Cameroun','05/03/2025','','',''),
        ('emploi','Responsable Comptable Senior','Afriland First Bank','Douala','Finance & Banque','CDI','450 000 - 650 000 FCFA/mois','25/03/2025','Poste de responsable comptable pour superviser la comptabilité générale et analytique.','https://optionfinance.net','Optionfinance','03/03/2025','','',''),
        ('emploi','Ingénieur Génie Civil — Projets Routiers','MINTP','Yaoundé','Génie Civil & BTP','Contrat','À négocier','30/03/2025','Ministère des Travaux Publics recrute des ingénieurs pour le suivi de projets routiers.','https://emploi.cm','Emploi Cameroun','02/03/2025','','',''),
        ('emploi','Coordinateur de Projet Développement Rural','Plan International','Bafoussam','Humanitaire & ONG','CDD','USD 2 000/mois','15/04/2025','Coordination de projets de développement communautaire dans les régions de l\'Ouest.','https://reliefweb.int','ReliefWeb Cameroun','04/03/2025','','',''),
        ('emploi','Data Analyst — Business Intelligence','MTN Cameroun','Douala','Informatique & Tech','CDI','350 000 - 500 000 FCFA','10/04/2025','Analyse des données clients et performance réseau pour améliorer l\'expérience utilisateur.','https://emploi.cm','Emploi Cameroun','06/03/2025','','',''),
        ('appel_offre','Construction du Pont sur le Wouri — Tronçon Douala-Limbe','MINTP','Douala','Génie Civil & BTP','','','15/04/2025','Appel d\'offres international pour la construction d\'un pont stratégique reliant Douala à Limbe.','https://armp.cm','ARMP','01/03/2025','AO/MINTP/2025/001','5 000 000 000 FCFA','Ministère des Travaux Publics'),
        ('appel_offre','Fourniture de Matériels Informatiques pour 150 Lycées','MINESEC','Yaoundé','Informatique & Tech','','','28/03/2025','Fourniture et installation de matériels informatiques dans 150 lycées publics du Cameroun.','https://armp.cm','ARMP','05/03/2025','AO/MINESEC/2025/042','850 000 000 FCFA','Ministère des Enseignements Secondaires'),
        ('appel_offre','Réhabilitation du Réseau d\'Eau Potable de Garoua','CDE','Garoua','Génie Civil & BTP','','','05/04/2025','Travaux de réhabilitation et extension du réseau d\'eau potable dans la ville de Garoua.','https://journaldesmarchespublics.com','Journal Marchés Publics','04/03/2025','AO/CDE/2025/007','2 300 000 000 FCFA','Camerounaise des Eaux'),
        ('appel_offre','Mission de Conseil en Organisation RH — SONARA','SONARA','Limbe','Administration & RH','','','20/03/2025','Recrutement d\'un cabinet conseil pour l\'audit et la réorganisation de la gestion RH.','https://armp.cm','ARMP','03/03/2025','AO/SONARA/2025/011','120 000 000 FCFA','Société Nationale de Raffinage'),
    ]
    now_str = now_iso()
    conn.executemany('''INSERT INTO offers(offer_type,title,organization,location,sector,contract_type,salary,deadline,description,url,source_name,posted_date,reference,budget,authority,scraped_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                     [(o[0],o[1],o[2],o[3],o[4],o[5],o[6],o[7],o[8],o[9],o[10],o[11],o[12],o[13],o[14],now_str) for o in offers])
    conn.commit()
    print('✅ DB seeded with demo data')

def row_to_dict(row):
    return dict(row) if row else None

# ─── Scraper ──────────────────────────────────────────────────────────────────
class ScraperEngine:
    def __init__(self): self.running = {}

    def _guess_sector(self, title):
        t = title.lower()
        for sector, kws in [
            ('Informatique & Tech',['développeur','informatique','data','tech','digital','web','logiciel','software']),
            ('Finance & Banque',['comptable','finance','banque','audit','trésorerie']),
            ('Santé',['médecin','infirmier','santé','pharmacie','hôpital','clinique']),
            ('Éducation',['enseignant','professeur','formateur','université','école']),
            ('Génie Civil & BTP',['génie civil','btp','construction','architecte','topographe']),
            ('Télécoms',['télécom','réseau','orange','mtn','camtel']),
            ('Agriculture',['agriculture','élevage','agro','plantation','cacao']),
            ('Transport & Logistique',['transport','logistique','chauffeur','supply chain']),
            ('Humanitaire & ONG',['ong','humanitaire','ngo','unicef','pnud','fao']),
            ('Administration & RH',['administrateur','secrétaire','rh','ressources humaines','manager']),
        ]:
            if any(k in t for k in kws): return sector
        return 'Autre'

    def scrape_source(self, source_id):
        conn = get_db()
        src = row_to_dict(conn.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone())
        if not src: conn.close(); return
        now = now_iso()
        conn.execute('INSERT INTO scrape_logs(source_id,source_name,status,started_at) VALUES(?,?,?,?)',
                     (source_id,src['name'],'running',now))
        conn.commit()
        log_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        try:
            self.running[source_id] = True
            results = self._fetch(src)
            new_count = 0
            for item in results:
                existing = conn.execute('SELECT id FROM offers WHERE url=? AND source_name=?',(item.get('url',''),src['name'])).fetchone()
                if not existing and item.get('title'):
                    conn.execute('''INSERT INTO offers(offer_type,title,organization,location,description,sector,url,source_name,source_id,posted_date,reference,budget,authority,scraped_at)
                                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                                 (item.get('offer_type',src['source_type']),item['title'],item.get('organization',''),
                                  item.get('location','Cameroun'),item.get('description',''),item.get('sector',''),
                                  item.get('url',''),src['name'],source_id,now_fmt('%d/%m/%Y'),
                                  item.get('reference',''),item.get('budget',''),item.get('authority',''),now_iso()))
                    new_count += 1
            conn.execute('UPDATE sources SET last_scraped=?,total_found=total_found+? WHERE id=?',(now_iso(),new_count,source_id))
            conn.execute('UPDATE scrape_logs SET status=?,found=?,new_items=?,ended_at=? WHERE id=?',
                        ('success',len(results),new_count,now_iso(),log_id))
            conn.commit()
        except Exception as e:
            conn.execute('UPDATE scrape_logs SET status=?,message=?,ended_at=? WHERE id=?',
                        ('error',str(e)[:500],now_iso(),log_id))
            conn.commit()
        finally:
            self.running[source_id] = False
            conn.close()

    # Sites JS-heavy nécessitant un navigateur headless
    JS_SITES = ['minajobs.net', 'louma-jobs.com', 'armp.cm', 'emploi.cm', 'camjob.net', 'unjobs.org']

    def _get_html(self, url):
        import urllib.request
        HEADERS = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,*/*;q=0.9',
            'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8',
        }
        needs_js = any(js in url for js in self.JS_SITES)
        if needs_js:
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    page = browser.new_page()
                    page.set_extra_http_headers({'Accept-Language': 'fr-FR,fr;q=0.9'})
                    page.goto(url, wait_until='networkidle', timeout=30000)
                    try:
                        page.wait_for_selector('h2,h3,article,.job,.offre', timeout=8000)
                    except:
                        pass
                    html = page.content()
                    browser.close()
                    return html, 'playwright'
            except ImportError:
                pass
            except Exception:
                pass
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode('utf-8', errors='replace'), 'urllib'
        except Exception as e:
            raise Exception(f"Acces impossible a {url}: {e}")

    def _fetch(self, src):
        url = src['url']
        if 'minajobs.net' in url:
            return self._spider_minajobs(src)
        elif 'louma-jobs.com' in url:
            return self._spider_louma(src)
        elif 'cameroondesks.com' in url:
            return self._spider_cameroondesks(src)
        elif 'infosconcourseducation.com' in url or 'infosconcours' in url:
            return self._spider_infosconcours(src)
        elif 'unjobs.org' in url:
            return self._spider_unjobs(src)
        return self._spider_generic(src)

    # ── Spider dédié MinaJobs ─────────────────────────────────────────────────
    def _spider_minajobs(self, src):
        """
        Spider spécifique pour cameroun.minajobs.net
        Structure HTML :
          Chaque offre est un bloc répété contenant :
            - Un lien <a href="/offre-xxx"> avec le titre en texte
            - L'organisation juste après le lien
            - La ville/region dans l'URL ou dans le texte
          Pattern texte : "Titre · Organisation | ville-region-cameroun | Publiée depuis X"
        On scrape plusieurs pages régionales pour maximiser la collecte.
        """
        import urllib.request
        from urllib.parse import urljoin

        PAGES = [
            'https://cameroun.minajobs.net/offres-emplois-stages-a/tout-le-cameroun',
            'https://cameroun.minajobs.net/offres-emplois-stages-a/douala-region-littoral-cameroun',
            'https://cameroun.minajobs.net/offres-emplois-stages-a/yaounde-region-centre-cameroun',
            'https://cameroun.minajobs.net/offres-emplois-stages-a/bafoussam-region-ouest-cameroun',
            'https://cameroun.minajobs.net/offres-emplois-stages-a/garoua-region-nord-cameroun',
        ]

        HEADERS = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8',
            'Referer': 'https://cameroun.minajobs.net/',
        }

        results = []
        seen_urls = set()

        for page_url in PAGES:
            try:
                req = urllib.request.Request(page_url, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
            except Exception:
                continue  # Passer à la page suivante si une échoue

            # ── Extraction des blocs d'offres ──
            # MinaJobs répète chaque offre 2 fois dans le HTML (mobile + desktop)
            # On extrait les liens vers les offres individuelles
            # Pattern URL: /offre-emploi-XXXX ou /offre-stage-XXXX

            # 1. Extraire tous les liens d'offres individuelles
            offer_links = re.findall(
                r'href="((?:https://cameroun\.minajobs\.net)?/offre-(?:emploi|stage|appel)[^"]*)"',
                html, re.I
            )
            # Dédupliquer les liens
            unique_links = []
            for lnk in offer_links:
                full = lnk if lnk.startswith('http') else f'https://cameroun.minajobs.net{lnk}'
                if full not in seen_urls:
                    seen_urls.add(full)
                    unique_links.append(full)

            # 2. Extraire titre + organisation depuis le HTML de la liste
            # Structure répétée : <a href="/offre-...">TITRE</a> ... ORGANISATION | ville | Publiée depuis X
            # On récupère les blocs complets autour de chaque lien d'offre
            block_pattern = re.compile(
                r'href="(?:https://cameroun\.minajobs\.net)?(/offre-[^"]+)"[^>]*>\s*(.*?)\s*</a>'
                r'(?:.*?)\|\s*([^|<\n]+?)\s*\|\s*(?:Publiée depuis\s*(\d+))?',
                re.S | re.I
            )

            seen_titles = set()
            for m in block_pattern.finditer(html):
                slug    = m.group(1)
                raw_title = re.sub(r'<[^>]+>', '', m.group(2)).strip()
                raw_org   = re.sub(r'<[^>]+>', '', m.group(3)).strip() if m.group(3) else ''
                days_ago  = m.group(4) or ''

                # Nettoyage
                title = re.sub(r'\s+', ' ', raw_title).strip()
                org   = re.sub(r'\s+', ' ', raw_org).strip()

                # Filtres qualité
                if len(title) < 8 or len(title) > 400: continue
                if title in seen_titles: continue
                skip = ['minajobs','publiez vos offres','gratuit','whatsapp','newsletter',
                        'connexion','inscription','accueil','menu','chaine']
                if any(s in title.lower() for s in skip): continue
                if any(s in org.lower() for s in ['minajobs','tout-le-cameroun']): continue

                seen_titles.add(title)

                # URL complète
                offer_url = f'https://cameroun.minajobs.net{slug}'

                # Localisation depuis le slug URL
                location = self._minajobs_location_from_slug(slug)

                # Type d'offre
                offer_type = src['source_type']
                if 'appel' in slug.lower() or 'appel' in title.lower():
                    offer_type = 'appel_offre'
                elif 'stage' in slug.lower():
                    offer_type = 'emploi'

                # Date de publication approximative
                posted = ''
                if days_ago:
                    from datetime import timedelta
                    d = now_utc() - timedelta(days=int(days_ago))
                    posted = d.strftime('%d/%m/%Y')

                results.append({
                    'title':        title,
                    'organization': org,
                    'location':     location,
                    'url':          offer_url,
                    'offer_type':   offer_type,
                    'sector':       self._guess_sector(title + ' ' + org),
                    'posted_date':  posted,
                    'source_name':  src['name'],
                })

        # Si le pattern avec | n'a rien donné, fallback sur extraction simple des titres
        if not results:
            results = self._minajobs_fallback(src, PAGES[0], HEADERS)

        return results

    def _minajobs_location_from_slug(self, slug):
        """Extrait la ville depuis le slug de l'URL MinaJobs."""
        loc_map = {
            'douala': 'Douala', 'yaounde': 'Yaoundé', 'yaounde': 'Yaoundé',
            'bafoussam': 'Bafoussam', 'garoua': 'Garoua', 'maroua': 'Maroua',
            'bertoua': 'Bertoua', 'ngaoundere': 'Ngaoundéré', 'ebolowa': 'Ebolowa',
            'bamenda': 'Bamenda', 'buea': 'Buea', 'limbe': 'Limbé', 'kribi': 'Kribi',
            'edea': 'Edéa', 'nkongsamba': 'Nkongsamba',
        }
        slug_lower = slug.lower()
        for key, city in loc_map.items():
            if key in slug_lower:
                return city
        return 'Cameroun'

    def _minajobs_fallback(self, src, url, headers):
        """Fallback : extraction simple si le pattern principal échoue."""
        import urllib.request
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as r:
                html = r.read().decode('utf-8', errors='replace')
        except Exception as e:
            raise Exception(f"MinaJobs inaccessible: {e}")

        results = []
        seen = set()

        # Extraire uniquement les <a href="/offre-...">TITRE</a>
        for m in re.finditer(r'href="(/offre-[^"]+)"[^>]*>\s*([^<]{10,350}?)\s*</a>', html, re.I):
            slug, title = m.group(1), m.group(2).strip()
            title = re.sub(r'\s+', ' ', title).strip()
            if len(title) < 8 or title in seen: continue
            if any(s in title.lower() for s in ['minajobs','publiez','gratuit','connexion']): continue
            seen.add(title)
            results.append({
                'title':      title,
                'organization': '',
                'location':   self._minajobs_location_from_slug(slug),
                'url':        f'https://cameroun.minajobs.net{slug}',
                'offer_type': src['source_type'],
                'sector':     self._guess_sector(title),
            })

        if not results:
            results.append({
                'title': f'Voir toutes les offres — {src["name"]}',
                'organization': 'MinaJobs', 'location': 'Cameroun',
                'url': url, 'offer_type': src['source_type'],
                'description': 'Accédez à cameroun.minajobs.net pour consulter les offres.'
            })
        return results

    # ── Spider Louma-Jobs ─────────────────────────────────────────────────────
    def _spider_louma(self, src):
        """
        Louma-Jobs structure :
          <h3><a href="/cameroun/recrutements-emplois-stages/YYYY/slug/">TITRE</a></h3>
          + ville dans texte avant h3, catégorie, type contrat, date cloture
        On scrape la page principale + page 2.
        """
        import urllib.request
        from urllib.parse import urljoin
        BASE = 'https://louma-jobs.com/cameroun'
        PAGES = [
            f'{BASE}/recrutements-emplois-stages/',
            f'{BASE}/recrutements-emplois-stages/page/2/',
            f'{BASE}/recrutements-emplois-stages/page/3/',
        ]
        HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120',
               'Accept-Language':'fr-FR,fr;q=0.9'}
        results, seen = [], set()
        for page_url in PAGES:
            try:
                req = urllib.request.Request(page_url, headers=HDR)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
            except: continue

            # Extraire les blocs d'offres — chaque offre a un <h3> avec lien
            # Pattern: ville\n\n### [TITRE](url)\ncatégories\nType\ndate cloture
            blocks = re.findall(
                r'(Douala|Yaoundé|Yaound&#233;|Cameroun|Bafoussam|Garoua|Maroua|Bamenda|Buea|Limbe|Kribi|Ngaoundéré)?\s*'
                r'<h3[^>]*>\s*<a\s+href="([^"]+)"[^>]*>(.*?)</a>\s*</h3>'
                r'(?:.*?cat[eé]gories?\s*:\s*([^\n<]+))?'
                r'(?:.*?Type\s*:\s*([^\n<]+))?'
                r'(?:.*?date\s+cloture\s*:\s*([^\n<]+))?',
                html, re.S | re.I
            )
            for m in blocks:
                ville_raw, url_rel, title_raw, cats, contract, deadline = m
                title = re.sub(r'<[^>]+>', '', title_raw).strip()
                title = re.sub(r'\s+', ' ', title).strip()
                if len(title) < 5 or title in seen: continue
                skip = ['whatsapp','telegram','newsletter','rejoignez','restez informé']
                if any(s in title.lower() for s in skip): continue
                seen.add(title)
                location = ville_raw.replace('&#233;', 'é').strip() if ville_raw else 'Cameroun'
                offer_url = url_rel if url_rel.startswith('http') else urljoin(BASE, url_rel)
                contract_clean = re.sub(r'\s+', ' ', contract or '').strip()
                deadline_clean = re.sub(r'\s+', ' ', deadline or '').strip()
                sector = self._guess_sector(title + ' ' + (cats or ''))
                results.append({
                    'title': title, 'organization': '',
                    'location': location, 'url': offer_url,
                    'offer_type': src['source_type'], 'sector': sector,
                    'contract_type': contract_clean[:80], 'deadline': deadline_clean[:40],
                })
        # Fallback si les blocs complexes n'ont rien donné
        if not results:
            results = self._louma_fallback(src, HDR)
        return results

    def _louma_fallback(self, src, HDR):
        import urllib.request
        from urllib.parse import urljoin
        url = 'https://louma-jobs.com/cameroun/recrutements-emplois-stages/'
        try:
            req = urllib.request.Request(url, headers=HDR)
            with urllib.request.urlopen(req, timeout=20) as r:
                html = r.read().decode('utf-8', errors='replace')
        except Exception as e:
            raise Exception(f"Louma inaccessible: {e}")
        results, seen = [], set()
        for m in re.finditer(r'<h3[^>]*>\s*<a\s+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S|re.I):
            offer_url, title_raw = m.group(1), m.group(2)
            title = re.sub(r'<[^>]+>', '', title_raw).strip()
            title = re.sub(r'\s+', ' ', title).strip()
            if len(title) < 5 or title in seen: continue
            if any(s in title.lower() for s in ['whatsapp','telegram','rejoignez']): continue
            seen.add(title)
            full_url = offer_url if offer_url.startswith('http') else urljoin('https://louma-jobs.com', offer_url)
            results.append({'title': title, 'organization': '', 'location': 'Cameroun',
                           'url': full_url, 'offer_type': src['source_type'],
                           'sector': self._guess_sector(title)})
        return results

    # ── Spider CameroonDesks (Blogger) ────────────────────────────────────────
    def _spider_cameroondesks(self, src):
        """
        CameroonDesks = blog Blogger.
        Titres dans <h2><a href="https://www.cameroondesks.com/YYYY/MM/slug.html">TITRE</a></h2>
        On scrape les labels jobs, concours, stage, bourses.
        """
        import urllib.request
        from urllib.parse import urljoin
        PAGES = [
            'https://www.cameroondesks.com/search/label/jobs',
            'https://www.cameroondesks.com/search/label/offre%20d%27emploi',
            'https://www.cameroondesks.com/search/label/concours',
            'https://www.cameroondesks.com/search/label/stage',
        ]
        HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120',
               'Accept-Language':'fr-FR,fr;q=0.9', 'Referer':'https://www.cameroondesks.com/'}
        results, seen = [], set()
        for page_url in PAGES:
            try:
                req = urllib.request.Request(page_url, headers=HDR)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
            except: continue
            # Blogger: titres dans <h2 class="post-title ..."> ou <h3 class="post-title">
            # avec liens vers *.cameroondesks.com/YYYY/MM/slug.html
            for m in re.finditer(
                r'<h[23][^>]*class="[^"]*post-title[^"]*"[^>]*>\s*<a\s+href="([^"]+)"[^>]*>(.*?)</a>',
                html, re.S | re.I
            ):
                offer_url, title_raw = m.group(1), m.group(2)
                title = re.sub(r'<[^>]+>', '', title_raw).strip()
                title = re.sub(r'\s+', ' ', title).strip()
                if len(title) < 8 or title in seen: continue
                skip = ['read more','plus de détails','rejoindre','whatsapp']
                if any(s in title.lower() for s in skip): continue
                seen.add(title)
                # Déduire type d'offre depuis l'URL de la page source
                offer_type = src['source_type']
                if 'concours' in page_url: offer_type = 'emploi'
                elif 'stage' in page_url: offer_type = 'emploi'
                results.append({
                    'title': title, 'organization': 'Cameroon Desks',
                    'location': 'Cameroun', 'url': offer_url,
                    'offer_type': offer_type, 'sector': self._guess_sector(title),
                })
        # Fallback : h2 générique sur la homepage
        if not results:
            try:
                req = urllib.request.Request('https://www.cameroondesks.com/', headers=HDR)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
                for m in re.finditer(r'<h2[^>]*>\s*<a\s+href="(https://www\.cameroondesks\.com/[^"]+)"[^>]*>(.*?)</a>', html, re.S|re.I):
                    url_m, title_raw = m.group(1), m.group(2)
                    title = re.sub(r'<[^>]+>', '', title_raw).strip()
                    title = re.sub(r'\s+', ' ', title).strip()
                    if len(title) < 8 or title in seen: continue
                    seen.add(title)
                    results.append({'title':title,'organization':'Cameroon Desks','location':'Cameroun',
                                   'url':url_m,'offer_type':src['source_type'],'sector':self._guess_sector(title)})
            except: pass
        return results

    # ── Spider InfosConcours ──────────────────────────────────────────────────
    def _spider_infosconcours(self, src):
        """
        InfosConcours = WordPress.
        Articles dans <h2 class="entry-title"><a href="URL">TITRE</a></h2>
        On scrape emploi, recrutement, concours, stage, bourses.
        """
        import urllib.request
        PAGES = [
            'https://infosconcourseducation.com/category/offre-demploiss/',
            'https://infosconcourseducation.com/category/offre-demplois/',
            'https://infosconcourseducation.com/category/concours/',
            'https://infosconcourseducation.com/category/stage/',
            'https://infosconcourseducation.com/category/bourses/',
            'https://infosconcourseducation.com/category/offre-demploiss/page/2/',
            'https://infosconcourseducation.com/category/offre-demplois/page/2/',
        ]
        HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120',
               'Accept-Language':'fr-FR,fr;q=0.9'}
        results, seen = [], set()
        for page_url in PAGES:
            try:
                req = urllib.request.Request(page_url, headers=HDR)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
            except: continue
            # WordPress classique : <h2 class="entry-title"> ou <h3 class="entry-title">
            for m in re.finditer(
                r'<h[23][^>]*class="[^"]*(?:entry-title|post-title)[^"]*"[^>]*>\s*(?:<a\s+href="([^"]+)"[^>]*>)?(.*?)(?:</a>)?\s*</h[23]>',
                html, re.S | re.I
            ):
                offer_url, title_raw = m.group(1) or '', m.group(2)
                title = re.sub(r'<[^>]+>', '', title_raw).strip()
                title = re.sub(r'\s+', ' ', title).strip()
                if len(title) < 8 or title in seen: continue
                skip = ['connexion','inscription','accueil','menu','rejoindre','whatsapp','groupe vip']
                if any(s in title.lower() for s in skip): continue
                seen.add(title)
                # Offre type: concours/bourse = emploi, stage = emploi
                offer_type = src['source_type']
                results.append({
                    'title': title, 'organization': 'InfosConcours Education',
                    'location': 'Cameroun', 'url': offer_url or page_url,
                    'offer_type': offer_type, 'sector': self._guess_sector(title),
                })
        return results

    # ── Spider UNJobs ─────────────────────────────────────────────────────────
    def _spider_unjobs(self, src):
        """
        UNJobs.org — offres ONU/ONG internationales au Cameroun.
        Structure : <div class="j"> contenant titre, organisation, deadline.
        Pages: /duty_stations/yao (Yaoundé), /duty_stations/cameroon
        """
        import urllib.request
        PAGES = [
            'https://unjobs.org/duty_stations/yao',
            'https://unjobs.org/duty_stations/cameroon',
            'https://unjobs.org/duty_stations/yao/2',
        ]
        HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120',
               'Accept':'text/html,application/xhtml+xml,*/*',
               'Accept-Language':'en-US,en;q=0.9,fr;q=0.8',
               'Referer':'https://unjobs.org/'}
        results, seen = [], set()
        for page_url in PAGES:
            try:
                req = urllib.request.Request(page_url, headers=HDR)
                with urllib.request.urlopen(req, timeout=20) as r:
                    html = r.read().decode('utf-8', errors='replace')
            except: continue
            # UNJobs: <div class="j"><a href="/vacancies/XXXX">TITRE</a>...ORG...DEADLINE
            for m in re.finditer(
                r'<div[^>]*class="[^"]*\bj\b[^"]*"[^>]*>.*?'
                r'<a\s+href="(/vacancies/[^"]+)"[^>]*>(.*?)</a>'
                r'(.*?)</div>',
                html, re.S | re.I
            ):
                slug, title_raw, rest = m.group(1), m.group(2), m.group(3)
                title = re.sub(r'<[^>]+>', '', title_raw).strip()
                title = re.sub(r'\s+', ' ', title).strip()
                if len(title) < 5 or title in seen: continue
                seen.add(title)
                # Extraire organisation depuis le reste du bloc
                org_m = re.search(r'<(?:span|div)[^>]*class="[^"]*(?:org|organization|source)[^"]*"[^>]*>(.*?)</', rest, re.S|re.I)
                org = re.sub(r'<[^>]+>', '', org_m.group(1)).strip() if org_m else 'ONU/ONG'
                # Deadline
                dl_m = re.search(r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})', rest)
                deadline = dl_m.group(1) if dl_m else ''
                results.append({
                    'title': title, 'organization': org,
                    'location': 'Yaoundé', 'url': f'https://unjobs.org{slug}',
                    'offer_type': src['source_type'], 'sector': 'Humanitaire & ONG',
                    'deadline': deadline,
                })
            # Fallback: liens simples /vacancies/
            if not results:
                for m in re.finditer(r'<a\s+href="(/vacancies/[^"]+)"[^>]*>([^<]{10,300})</a>', html, re.I):
                    slug, title = m.group(1), m.group(2).strip()
                    if title in seen or len(title) < 8: continue
                    seen.add(title)
                    results.append({'title': title, 'organization': 'ONU/ONG',
                                   'location': 'Yaoundé', 'url': f'https://unjobs.org{slug}',
                                   'offer_type': src['source_type'], 'sector': 'Humanitaire & ONG'})
        return results

    # ── Spider générique amélioré (fallback universel) ────────────────────────
    def _spider_generic(self, src):
        import urllib.request
        from urllib.parse import urljoin
        url = src['url']
        HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
               'Accept':'text/html,application/xhtml+xml,*/*;q=0.9',
               'Accept-Language':'fr-FR,fr;q=0.9,en;q=0.8'}
        try:
            req = urllib.request.Request(url, headers=HDR)
            with urllib.request.urlopen(req, timeout=20) as r:
                html = r.read().decode('utf-8', errors='replace')
        except Exception as e:
            raise Exception(f"Accès impossible: {e}")

        results, seen = [], set()
        SKIP = {'menu','accueil','contact','connexion','inscription','home','login',
                'register','newsletter','whatsapp','telegram','facebook','twitter',
                'youtube','instagram','apropos','à propos','politique'}

        # Priorité 1 — liens WordPress/Blogger courants
        for m in re.finditer(
            r'<(?:h[123]|a)[^>]*class="[^"]*(?:entry-title|post-title|job-title|offer-title)[^"]*"[^>]*>'
            r'(?:\s*<a\s+href="([^"]+)"[^>]*>)?(.*?)(?:</a>)?\s*</(?:h[123]|a)>',
            html, re.S | re.I
        ):
            offer_url, title_raw = m.group(1) or url, m.group(2)
            title = re.sub(r'<[^>]+>', '', title_raw).strip()
            title = re.sub(r'\s+', ' ', title)
            if 8 <= len(title) <= 350 and title not in seen and not any(s in title.lower() for s in SKIP):
                seen.add(title)
                results.append({'title': title, 'organization': src['name'], 'location': 'Cameroun',
                                'url': offer_url if offer_url.startswith('http') else urljoin(url, offer_url),
                                'offer_type': src['source_type'], 'sector': self._guess_sector(title)})

        # Priorité 2 — H2/H3 génériques avec liens
        if len(results) < 3:
            for m in re.finditer(r'<h[23][^>]*>\s*<a\s+href="([^"#][^"]*)"[^>]*>(.*?)</a>\s*</h[23]>', html, re.S|re.I):
                offer_url, title_raw = m.group(1), m.group(2)
                title = re.sub(r'<[^>]+>', '', title_raw).strip()
                title = re.sub(r'\s+', ' ', title)
                if 8 <= len(title) <= 350 and title not in seen and not any(s in title.lower() for s in SKIP):
                    seen.add(title)
                    full_url = offer_url if offer_url.startswith('http') else urljoin(url, offer_url)
                    results.append({'title': title, 'organization': src['name'], 'location': 'Cameroun',
                                   'url': full_url, 'offer_type': src['source_type'], 'sector': self._guess_sector(title)})

        if not results:
            results.append({'title': f'Voir offres — {src["name"]}', 'organization': src['name'],
                           'location': 'Cameroun', 'url': url, 'offer_type': src['source_type'],
                           'description': f'Accédez à {url} pour consulter les offres.'})
        return results

    def scrape_all(self):
        conn = get_db()
        sources = conn.execute('SELECT id FROM sources WHERE is_active=1').fetchall()
        conn.close()
        for s in sources:
            if not self.running.get(s['id']):
                threading.Thread(target=self.scrape_source,args=(s['id'],),daemon=True).start()

scraper = ScraperEngine()

# Initialiser la DB au démarrage (Gunicorn + Flask)
init_db()

# ─── Routes ───────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    conn = get_db()
    stats = {
        'total': conn.execute('SELECT COUNT(*) FROM offers WHERE is_active=1').fetchone()[0],
        'emploi': conn.execute("SELECT COUNT(*) FROM offers WHERE is_active=1 AND offer_type='emploi'").fetchone()[0],
        'ao': conn.execute("SELECT COUNT(*) FROM offers WHERE is_active=1 AND offer_type='appel_offre'").fetchone()[0],
        'sources': conn.execute('SELECT COUNT(*) FROM sources WHERE is_active=1').fetchone()[0],
        'new_today': conn.execute("SELECT COUNT(*) FROM offers WHERE is_active=1 AND scraped_at>=?",(( now_utc()-timedelta(days=1)).isoformat(),)).fetchone()[0],
        'favorites': conn.execute('SELECT COUNT(*) FROM offers WHERE is_active=1 AND is_favorite=1').fetchone()[0],
    }
    recent = [dict(r) for r in conn.execute('SELECT * FROM offers WHERE is_active=1 ORDER BY scraped_at DESC LIMIT 8').fetchall()]
    conn.close()
    return render_template('index.html', stats=stats, recent=recent)

@app.route('/offers')
def offers(): return render_template('offers.html')

@app.route('/sources')
def sources_page(): return render_template('sources.html')

@app.route('/reports')
def reports(): return render_template('reports.html')

# ─── API Offers ───────────────────────────────────────────────────────────────
@app.route('/api/offers')
def api_offers():
    page = request.args.get('page',1,type=int)
    per_page = request.args.get('per_page',20,type=int)
    offset = (page-1)*per_page
    where,params = ['is_active=1'],[]
    if t := request.args.get('type'): where.append('offer_type=?'); params.append(t)
    if s := request.args.get('sector'): where.append('sector LIKE ?'); params.append(f'%{s}%')
    if l := request.args.get('location'): where.append('location LIKE ?'); params.append(f'%{l}%')
    if kw := request.args.get('q'): where.append('(title LIKE ? OR organization LIKE ? OR description LIKE ?)'); params+=[f'%{kw}%',f'%{kw}%',f'%{kw}%']
    if request.args.get('favorites')=='true': where.append('is_favorite=1')
    if sid := request.args.get('source_id'): where.append('source_id=?'); params.append(int(sid))
    w = ' AND '.join(where)
    conn = get_db()
    total = conn.execute(f'SELECT COUNT(*) FROM offers WHERE {w}',params).fetchone()[0]
    rows = conn.execute(f'SELECT * FROM offers WHERE {w} ORDER BY scraped_at DESC LIMIT ? OFFSET ?',params+[per_page,offset]).fetchall()
    conn.close()
    import math
    return jsonify({'offers':[dict(r) for r in rows],'total':total,'page':page,'pages':math.ceil(total/per_page)})

@app.route('/api/offers/<int:oid>')
def api_offer(oid):
    conn = get_db()
    r = conn.execute('SELECT * FROM offers WHERE id=?',(oid,)).fetchone()
    conn.close()
    return jsonify(dict(r)) if r else ('not found',404)

@app.route('/api/offers/<int:oid>/favorite',methods=['POST'])
def toggle_fav(oid):
    conn = get_db()
    r = conn.execute('SELECT is_favorite FROM offers WHERE id=?',(oid,)).fetchone()
    new_val = 0 if r and r['is_favorite'] else 1
    conn.execute('UPDATE offers SET is_favorite=? WHERE id=?',(new_val,oid)); conn.commit(); conn.close()
    return jsonify({'is_favorite':bool(new_val)})

@app.route('/api/offers/<int:oid>',methods=['DELETE'])
def del_offer(oid):
    conn = get_db(); conn.execute('UPDATE offers SET is_active=0 WHERE id=?',(oid,)); conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/api/offers/add',methods=['POST'])
def add_offer():
    d = request.get_json()
    if not d.get('title'): return jsonify({'error':'Title required'}),400
    conn = get_db()
    conn.execute('''INSERT INTO offers(offer_type,title,organization,location,description,sector,contract_type,salary,deadline,url,source_name,reference,budget,authority,scraped_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                 (d.get('offer_type','emploi'),d['title'],d.get('organization',''),d.get('location','Cameroun'),
                  d.get('description',''),d.get('sector',''),d.get('contract_type',''),d.get('salary',''),
                  d.get('deadline',''),d.get('url',''),'Manuel',d.get('reference',''),d.get('budget',''),
                  d.get('authority',''),now_iso()))
    oid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.commit(); conn.close()
    return jsonify({'success':True,'id':oid})

# ─── API Sources ──────────────────────────────────────────────────────────────
@app.route('/api/sources')
def api_sources():
    conn = get_db(); rows = conn.execute('SELECT * FROM sources ORDER BY created_at DESC').fetchall(); conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/sources/add',methods=['POST'])
def add_source():
    d = request.get_json()
    conn = get_db()
    conn.execute('INSERT INTO sources(name,url,source_type,scrape_freq,is_active,notes,created_at) VALUES(?,?,?,?,?,?,?)',
                 (d['name'],d['url'],d.get('source_type','emploi'),d.get('scrape_freq',60),
                  1 if d.get('is_active',True) else 0,d.get('notes',''),now_iso()))
    sid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    s = dict(conn.execute('SELECT * FROM sources WHERE id=?',(sid,)).fetchone())
    conn.commit(); conn.close()
    return jsonify({'success':True,'id':sid,'source':s})

@app.route('/api/sources/<int:sid>',methods=['PUT'])
def update_source(sid):
    d = request.get_json(); conn = get_db()
    conn.execute('UPDATE sources SET name=?,url=?,source_type=?,scrape_freq=?,is_active=?,notes=? WHERE id=?',
                 (d['name'],d['url'],d['source_type'],d['scrape_freq'],1 if d['is_active'] else 0,d.get('notes',''),sid))
    conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/api/sources/<int:sid>',methods=['DELETE'])
def del_source(sid):
    conn = get_db(); conn.execute('DELETE FROM sources WHERE id=?',(sid,)); conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/api/sources/<int:sid>/scrape',methods=['POST'])
def trigger_scrape(sid):
    conn = get_db(); s = conn.execute('SELECT * FROM sources WHERE id=?',(sid,)).fetchone(); conn.close()
    if not s: return jsonify({'success':False,'message':'Source introuvable'})
    if scraper.running.get(sid): return jsonify({'success':False,'message':'Déjà en cours'})
    threading.Thread(target=scraper.scrape_source,args=(sid,),daemon=True).start()
    return jsonify({'success':True,'message':f'Scraping de "{s["name"]}" lancé'})

@app.route('/api/sources/scrape-all',methods=['POST'])
def scrape_all():
    threading.Thread(target=scraper.scrape_all,daemon=True).start()
    return jsonify({'success':True,'message':'Scraping de toutes les sources lancé'})

@app.route('/api/sources/<int:sid>/status')
def source_status(sid):
    conn = get_db()
    log = conn.execute('SELECT * FROM scrape_logs WHERE source_id=? ORDER BY started_at DESC LIMIT 1',(sid,)).fetchone()
    conn.close()
    return jsonify({'running':scraper.running.get(sid,False),'last_log':dict(log) if log else None})

# ─── Stats ────────────────────────────────────────────────────────────────────
@app.route('/api/stats')
def api_stats():
    conn = get_db()
    sectors = conn.execute("SELECT sector,COUNT(*) as c FROM offers WHERE is_active=1 AND sector!='' GROUP BY sector ORDER BY c DESC LIMIT 10").fetchall()
    locations = conn.execute("SELECT location,COUNT(*) as c FROM offers WHERE is_active=1 GROUP BY location ORDER BY c DESC LIMIT 8").fetchall()
    src_stats = conn.execute("SELECT source_name,COUNT(*) as c FROM offers WHERE is_active=1 GROUP BY source_name ORDER BY c DESC LIMIT 10").fetchall()
    daily = []
    for i in range(7):
        day = now_utc()-timedelta(days=6-i)
        d0 = day.replace(hour=0,minute=0,second=0).isoformat()
        d1 = day.replace(hour=23,minute=59,second=59).isoformat()
        c = conn.execute("SELECT COUNT(*) FROM offers WHERE is_active=1 AND scraped_at>=? AND scraped_at<=?",(d0,d1)).fetchone()[0]
        daily.append({'date':day.strftime('%d/%m'),'count':c})
    logs = conn.execute('SELECT * FROM scrape_logs ORDER BY started_at DESC LIMIT 20').fetchall()
    total = conn.execute('SELECT COUNT(*) FROM offers WHERE is_active=1').fetchone()[0]
    emploi = conn.execute("SELECT COUNT(*) FROM offers WHERE is_active=1 AND offer_type='emploi'").fetchone()[0]
    conn.close()
    return jsonify({
        'total':total,'emploi':emploi,'appel_offre':total-emploi,
        'favorites':0,'sources_count':0,'new_today':0,
        'sectors':[{'name':r[0],'count':r[1]} for r in sectors],
        'locations':[{'name':r[0],'count':r[1]} for r in locations],
        'sources_stats':[{'name':r[0],'count':r[1]} for r in src_stats],
        'daily':daily,
        'logs':[{'source_name':l['source_name'],'status':l['status'],'found':l['found'],
                 'new_items':l['new_items'],'message':l['message'] or '','started_at':l['started_at'][:16]} for l in logs]
    })

# ─── Export Excel ─────────────────────────────────────────────────────────────
@app.route('/api/export/excel')
def export_excel():
    try: import openpyxl; from openpyxl.styles import Font,PatternFill,Alignment,Border,Side; from openpyxl.utils import get_column_letter
    except: return jsonify({'error':'openpyxl non disponible'}),500

    where,params = ['is_active=1'],[]
    if t := request.args.get('type'): where.append('offer_type=?'); params.append(t)
    if s := request.args.get('sector'): where.append('sector LIKE ?'); params.append(f'%{s}%')
    if kw := request.args.get('q'): where.append('title LIKE ?'); params.append(f'%{kw}%')
    conn = get_db()
    items = conn.execute(f'SELECT * FROM offers WHERE {" AND ".join(where)} ORDER BY scraped_at DESC',params).fetchall()
    conn.close()

    wb = openpyxl.Workbook()
    thin = Border(*[Side(style='thin',color='DDDDDD')]*4)
    thin = Border(left=Side(style='thin',color='DDDDDD'),right=Side(style='thin',color='DDDDDD'),top=Side(style='thin',color='DDDDDD'),bottom=Side(style='thin',color='DDDDDD'))
    def hdr(cell, color='1B5E20'):
        cell.font=Font(color='FFFFFF',bold=True,size=11,name='Calibri')
        cell.fill=PatternFill(start_color=color,end_color=color,fill_type='solid')
        cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
        cell.border=thin

    ws1=wb.active; ws1.title='Toutes les offres'
    cols=['#','Type','Titre','Organisation','Ville','Secteur','Contrat','Salaire','Deadline','Source','Lien','Date']
    widths=[5,14,45,28,16,22,16,20,14,20,40,14]
    for i,(h,w) in enumerate(zip(cols,widths),1):
        hdr(ws1.cell(row=1,column=i,value=h)); ws1.column_dimensions[get_column_letter(i)].width=w
    ws1.row_dimensions[1].height=26
    ef=PatternFill(start_color='E3F2FD',end_color='E3F2FD',fill_type='solid')
    af=PatternFill(start_color='FFF8E1',end_color='FFF8E1',fill_type='solid')
    wf=PatternFill(start_color='FFFFFF',end_color='FFFFFF',fill_type='solid')
    la=Alignment(horizontal='left',vertical='top',wrap_text=True); ca=Alignment(horizontal='center',vertical='center')
    for ri,o in enumerate(items,2):
        f=ef if o['offer_type']=='emploi' else af if ri%2==0 else wf
        vals=[ri-1,'Emploi' if o['offer_type']=='emploi' else "Appel d'offre",o['title'] or '',o['organization'] or '',
              o['location'] or '',o['sector'] or '',o['contract_type'] or '',o['salary'] or '',o['deadline'] or '',
              o['source_name'] or '',o['url'] or '',(o['scraped_at'] or '')[:10]]
        for ci,v in enumerate(vals,1):
            c=ws1.cell(row=ri,column=ci,value=v); c.fill=f; c.border=thin; c.alignment=ca if ci<=2 else la

    ws2=wb.create_sheet("Appels d'Offres")
    cols2=['#','Référence','Titre','Autorité','Organisation','Ville','Secteur','Budget','Deadline','Source','Lien']
    ws2c=[5,18,45,28,25,16,22,20,14,20,40]
    for i,(h,w) in enumerate(zip(cols2,ws2c),1):
        hdr(ws2.cell(row=1,column=i,value=h),'E65100'); ws2.column_dimensions[get_column_letter(i)].width=w
    ws2.row_dimensions[1].height=26
    ao_f=PatternFill(start_color='FFF3E0',end_color='FFF3E0',fill_type='solid')
    for ri,o in enumerate([x for x in items if x['offer_type']=='appel_offre'],2):
        f=ao_f if ri%2==0 else wf
        vals=[ri-1,o['reference'] or '',o['title'] or '',o['authority'] or '',o['organization'] or '',
              o['location'] or '',o['sector'] or '',o['budget'] or '',o['deadline'] or '',o['source_name'] or '',o['url'] or '']
        for ci,v in enumerate(vals,1):
            c=ws2.cell(row=ri,column=ci,value=v); c.fill=f; c.border=thin; c.alignment=ca if ci<=2 else la

    ws3=wb.create_sheet('Statistiques')
    ws3.column_dimensions['A'].width=35; ws3.column_dimensions['B'].width=20
    ws3.merge_cells('A1:B1'); t=ws3['A1']; t.value=f"CamerJob Watch — Export du {now_fmt('%d/%m/%Y %H:%M')}"
    t.font=Font(color='FFFFFF',bold=True,size=13); t.fill=PatternFill(start_color='37474F',end_color='37474F',fill_type='solid')
    t.alignment=Alignment(horizontal='center',vertical='center'); ws3.row_dimensions[1].height=30
    rows3=[['',''],['RÉSUMÉ',''],[f'Total offres',len(items)],[f"Offres d'emploi",sum(1 for x in items if x['offer_type']=='emploi')],[f"Appels d'offres",sum(1 for x in items if x['offer_type']=='appel_offre')],['','']]
    from collections import Counter
    for s,c in Counter(o['sector'] for o in items if o['sector']).most_common(10): rows3.append([s,c])
    for ri,row in enumerate(rows3,2):
        for ci,v in enumerate(row,1):
            cell=ws3.cell(row=ri,column=ci,value=v)
            if v=='RÉSUMÉ': cell.font=Font(bold=True,color='1B5E20',size=12)

    for ws in [ws1,ws2]: ws.freeze_panes='A2'
    out=io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,download_name=f"camerajob_{now_fmt('%Y%m%d_%H%M')}.xlsx")


# ─── Nouvelles pages ──────────────────────────────────────────────────────────
@app.route('/portails')
def portails():
    return render_template('portails.html')

@app.route('/cv')
def cv_page():
    return render_template('cv.html')

@app.route('/parametres')
def parametres():
    return render_template('parametres.html')

# ─── API Portails ──────────────────────────────────────────────────────────────
def _ensure_portails_table(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS portails (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, url TEXT NOT NULL,
        category TEXT DEFAULT 'Emploi',
        description TEXT, created_at TEXT
    )''')
    conn.commit()
    if conn.execute('SELECT COUNT(*) FROM portails').fetchone()[0] == 0:
        seed_portails = [
            ('MinaJobs Cameroun','https://minajobs.net','Emploi','Offres emplois et stages au Cameroun'),
            ('InfosConcours Education','https://infosconcourseducation.com','Concours','Concours, recrutements et bourses'),
            ('Louma Jobs','https://louma-jobs.com/cameroun/','Emploi','15000+ offres emploi Cameroun'),
            ('UNJobs Yaoundé','https://unjobs.org/duty_stations/yao','ONG/ONU','Offres ONU et ONG à Yaoundé'),
            ('Cameroon Desks','https://www.cameroondesks.com/','Emploi','Emplois, concours, bourses Cameroun'),
            ('Emploi.cm','https://www.emploi.cm/','Emploi','Principal portail emploi officiel'),
            ('Emploi Cari Africa','https://emploi.cm.cari.africa/emploi','Emploi','Offres emploi Cari Africa Cameroun'),
            ('JobArtis Cameroun','https://www.jobartiscameroun.com/emplois','Emploi','Emploi artisanat et services'),
            ('Alerte Emploi Cameroun','https://alerteemploicameroun.com','Emploi','Alertes emploi quotidiennes'),
            ('LinkedIn Cameroun','https://cm.linkedin.com/jobs/cameroun-jobs?countryRedirected=1','Emploi','Offres LinkedIn Cameroun'),
        ]
        conn.executemany('INSERT INTO portails(name,url,category,description,created_at) VALUES(?,?,?,?,?)',
                         [(n,u,c,d,now_iso()) for n,u,c,d in seed_portails])
        conn.commit()

@app.route('/api/portails')
def api_portails():
    conn = get_db()
    _ensure_portails_table(conn)
    rows = conn.execute('SELECT * FROM portails ORDER BY category,name').fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/portails/add', methods=['POST'])
def api_add_portail():
    d = request.get_json()
    if not d.get('name') or not d.get('url'):
        return jsonify({'error':'Nom et URL requis'}),400
    conn = get_db()
    _ensure_portails_table(conn)
    conn.execute('INSERT INTO portails(name,url,category,description,created_at) VALUES(?,?,?,?,?)',
                 (d['name'],d['url'],d.get('category','Emploi'),d.get('description',''),now_iso()))
    pid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.commit(); conn.close()
    return jsonify({'success':True,'id':pid})

@app.route('/api/portails/<int:pid>', methods=['DELETE'])
def api_del_portail(pid):
    conn = get_db()
    conn.execute('DELETE FROM portails WHERE id=?',(pid,))
    conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/api/offers/add-from-url', methods=['POST'])
def add_offer_from_url():
    import urllib.request
    d = request.get_json()
    url = d.get('url','').strip()
    if not url: return jsonify({'error':'URL requise'}),400
    HDR = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120',
           'Accept-Language':'fr-FR,fr;q=0.9','Accept':'text/html,*/*'}
    try:
        req = urllib.request.Request(url, headers=HDR)
        with urllib.request.urlopen(req, timeout=15) as r:
            html = r.read().decode('utf-8', errors='replace')
        tm = re.search(r'<title[^>]*>(.*?)</title>', html, re.S|re.I)
        title = re.sub(r'<[^>]+>','', tm.group(1) if tm else '').strip()
        title = re.sub(r'\s+',' ', title)[:250] or f'Offre depuis {url[:60]}'
        for sep in [' | ',' - ',' — ',' – ']:
            if sep in title: title = title.split(sep)[0].strip(); break
        org_m = re.search(r'property=["\']og:site_name["\'][^>]*content=["\']([^"\']*)["\']', html, re.I)
        org = org_m.group(1).strip() if org_m else re.sub(r'^https?://(www\.)?',"",url).split('/')[0]
        desc_m = re.search(r'name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', html, re.I)
        desc = desc_m.group(1).strip()[:500] if desc_m else ''
        if d.get('preview_only'):
            return jsonify({'title':title,'organization':org,'description':desc})
        conn = get_db()
        conn.execute('''INSERT INTO offers(offer_type,title,organization,location,description,sector,url,source_name,scraped_at)
                       VALUES(?,?,?,?,?,?,?,?,?)''',
                     (d.get('offer_type','emploi'),title,org,d.get('location','Cameroun'),
                      desc,scraper._guess_sector(title),url,'Manuel (URL)',now_iso()))
        oid = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        conn.commit(); conn.close()
        return jsonify({'success':True,'id':oid,'title':title,'organization':org})
    except Exception as e:
        return jsonify({'error':str(e)[:200]}),500

@app.route('/api/db/reset-offers', methods=['POST'])
def reset_offers():
    conn = get_db()
    conn.execute('UPDATE offers SET is_active=0')
    conn.commit(); conn.close()
    return jsonify({'success':True})

@app.route('/sw.js')
def service_worker():
    """Service Worker doit être servi depuis la racine pour le scope PWA"""
    return send_from_directory('static', 'sw.js',
                               mimetype='application/javascript',
                               max_age=0)

@app.route('/static/sw.js')
def service_worker_static():
    return send_from_directory('static', 'sw.js',
                               mimetype='application/javascript',
                               max_age=0)

if __name__=='__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    print(f'🚀 CamerJob Watch — http://0.0.0.0:{port}')
    print('📡 Accessible sur le réseau local LAN via votre adresse IP:5000')
    app.run(host='0.0.0.0', port=port, debug=debug)
