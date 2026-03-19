# 🚀 Déploiement CamerJob Watch sur Render.com
## Guide complet pas à pas — Peyou Said

---

## PRÉREQUIS (5 minutes)
- Un compte GitHub (gratuit) → https://github.com
- Un compte Render (gratuit) → https://render.com

---

## ÉTAPE 1 — Créer un compte GitHub

1. Va sur https://github.com/signup
2. Entre ton email, un mot de passe, un nom d'utilisateur
3. Confirme ton email
4. ✅ Compte créé

---

## ÉTAPE 2 — Mettre le projet sur GitHub

### Option A — Via le site GitHub (plus simple, sans ligne de commande)

1. Va sur https://github.com/new
2. Nom du dépôt : **camerajob-watch**
3. Visibilité : **Private** (recommandé) ou Public
4. Clique **"Create repository"**
5. Sur la page suivante, clique **"uploading an existing file"**
6. Glisse-dépose **TOUS** les fichiers du ZIP dans la zone
7. Clique **"Commit changes"**
8. ✅ Projet en ligne sur GitHub

### Option B — Via Git (si tu as Git installé)
```bash
# Dans le dossier du projet
git init
git add .
git commit -m "CamerJob Watch v2.0"
git branch -M main
git remote add origin https://github.com/TON_USERNAME/camerajob-watch.git
git push -u origin main
```

---

## ÉTAPE 3 — Créer le service sur Render

1. Va sur https://dashboard.render.com
2. Clique **"New +"** → **"Web Service"**
3. Clique **"Connect GitHub"** → Autorise Render à accéder à GitHub
4. Cherche et sélectionne **"camerajob-watch"**
5. Clique **"Connect"**

---

## ÉTAPE 4 — Configurer le service

Render détecte Python automatiquement. Vérifie ces paramètres :

| Champ | Valeur |
|-------|--------|
| **Name** | camerajob-watch |
| **Region** | Frankfurt (EU) — plus proche de l'Afrique |
| **Branch** | main |
| **Runtime** | Python 3 |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT --timeout 120` |
| **Plan** | Free |

6. Clique **"Create Web Service"**
7. ⏳ Attends 3-5 minutes que le build se termine

---

## ÉTAPE 5 — Ajouter un disque persistant (pour la base de données)

Sans disque, la base de données se réinitialise à chaque redémarrage !

1. Dans ton service Render → onglet **"Disks"**
2. Clique **"Add Disk"**
3. Configure :
   - **Name** : camerajob-data
   - **Mount Path** : /data
   - **Size** : 1 GB
4. Clique **"Save"**
5. Le service redémarre automatiquement

---

## ÉTAPE 6 — Accéder à ton application

Render te donne une URL du type :
```
https://camerajob-watch.onrender.com
```

✅ Ton application est maintenant accessible dans le monde entier !

---

## ÉTAPE 7 — Installer l'app sur mobile

1. Ouvre l'URL sur ton téléphone (Chrome Android ou Safari iPhone)
2. **Android** : Une bannière apparaît → clique "📲 Installer"
3. **iPhone** : Clique 🔗 Partager → "Sur l'écran d'accueil"

---

## ⚠️ Limitations du plan gratuit Render

| Limitation | Détail |
|-----------|--------|
| **Sommeil** | L'app s'endort après 15min d'inactivité |
| **Réveil** | Premier chargement prend 30-60 secondes |
| **CPU** | 0.1 CPU (suffisant pour usage personnel) |
| **RAM** | 512 MB |
| **Bande passante** | 100 GB/mois |

👉 Pour éviter le sommeil : abonnement Render Starter à 7$/mois

---

## 🔄 Mettre à jour l'application

Quand tu modifies des fichiers :

### Via GitHub (site web)
1. Va sur ton dépôt GitHub
2. Clique sur le fichier à modifier → ✏️ Edit
3. Modifie → Commit changes
4. Render détecte automatiquement et redéploie (2-3 min)

### Via Git
```bash
git add .
git commit -m "Mise à jour"
git push
```

---

## 🆘 Problèmes fréquents

**❌ "Build failed"**
→ Vérifie que requirements.txt est présent et complet

**❌ "Application error"**
→ Va dans Render → Logs → lis l'erreur

**❌ Base de données vide après redémarrage**
→ Le disque /data n'est pas configuré → Voir Étape 5

**❌ "Service unavailable" (première visite)**
→ Normal, l'app se réveille → Attends 60 secondes et recharge

---

Développé par **Peyou Said** · CamerJob Watch v2.0
