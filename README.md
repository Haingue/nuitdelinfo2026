# 🏭 Le défi Toyota : construisez votre usine logicielle

> **Chez Toyota, la qualité n'est pas contrôlée en bout de chaîne. Elle est construite, à chaque instant, par celles et ceux qui produisent.**
>
> Cette nuit, quel que soit le thème imposé, votre produit ne sera pas jugé seulement sur ce qu'il fait — mais sur **la façon dont vous l'avez fabriqué**.

---

## 🎯 Votre mission

Vous n'allez pas seulement développer une application. Vous allez construire une **usine logicielle** inspirée du Toyota Production System (TPS) :

- **Jidoka** — dès qu'un défaut apparaît, la ligne s'arrête : votre chaîne CI détecte et bloque la dégradation.
- **Kaizen** — amélioration continue : votre score ne vaut pas par sa valeur finale, mais par sa trajectoire.
- **Heijunka** — lissage : un rythme de production régulier vaut mieux qu'un rush de dernière minute.
- **Poka-yoke** — anti-erreur : des garde-fous qui empêchent le défaut d'entrer dans la chaîne.

<center>
    <img alt="Toyota Production System" src="resources/Toyota-Systeme-de-production-Maison.jpg" style="width:400px"/>
</center>

**Le produit qui gagne n'est pas celui qui fait le plus de fonctionnalités. C'est celui qui sort de la ligne avec la meilleure qualité, livré par l'usine la plus respectueuse de ses standards.**

---

## 📋 Comment participer

1. **Créez un repository GitHub public** pour votre équipe.
2. **Inscrivez-vous** via [ce lien](https://github.com/Haingue/nuitdelinfo2026/issues/new?template=inscription.yml) (issue d'inscription) avec :
   - le nom de votre équipe,
   - l'URL de votre repository,
   - la clé de votre organisation SonarCloud (voir [Procédure SonarCloud](#-procédure-sonarcloud-obligatoire)).
3. **Ajoutez le workflow généré** lors de votre inscription (fichier fourni dans l'issue, à copier tel quel dans `.github/workflows/`).
4. **Configurez votre token SonarCloud** dans les secrets GitHub (voir [Procédure SonarCloud](#-procédure-sonarcloud-obligatoire)).
5. **Poussez sur `main`** : notre usine exécute vos tests, mesure la qualité avec SonarCloud et audite vos dépendances.
6. **Suivez le [leaderboard en direct](https://haingue.github.io/nuitdelinfo2026/)** (mis à jour toutes les 15 minutes).

👉 Détails techniques : [Stack conseillée](#-stack-conseillée) · [Procédure SonarCloud](#-procédure-sonarcloud-obligatoire) · [Détails du scoring](#-détails-du-scoring)

---

## 🏆 Les critères d'évaluation (100 points + bonus/malus)

### A. Qualité à la livraison — 60 pts

| Critère                                                      | Points |
| ------------------------------------------------------------ | ------ |
| Quality Gate SonarCloud **vert** sur le dernier scan         | 20     |
| Note de maintenabilité (A = 15, B = 10, C = 5, D/E = 0)      | 15     |
| Note de sécurité (A = 10, B = 6, C = 3, D/E = 0)             | 10     |
| Couverture de tests (≥ 60 % = 10 pts, sinon proportionnelle) | 10     |
| Zéro vulnérabilité critique ou haute dans les dépendances    | 5      |

### B. Kaizen — votre trajectoire — 40 pts

| Critère                                                                     | Points |
| --------------------------------------------------------------------------- | ------ |
| **Pente de progression** : multi-critères, du premier scan de la nuit à maintenant | 20     |
| **Résilience (Jidoka)** : chaque Quality Gate rouge ramené au vert          | 10     |
| **Heijunka** : régularité des commits sur toute la nuit (pas de rush final) | 10     |

### C. Bonus & malus

|                                                        | Points  |
| ------------------------------------------------------ | ------- |
| 🟢 Aucun Quality Gate rouge resté plus de 30 minutes   | **+5**  |
| 🟢 Régression corrigée dans le commit suivant          | **+3**  |
| 🔴 Dernier scan en régression par rapport au précédent | **−5**  |
| 🔴 Quality Gate rouge à la fin de la nuit              | **−10** |
| 🔴 Projet hors sujet du thème général                  | **−50** |

👉 [Détails du calcul de chaque critère](#-détails-du-scoring)

---

## ⚠️ Contraintes d'éligibilité

Votre projet est évalué uniquement si **toutes** ces conditions sont respectées :

1. **Repo public** sur GitHub, accessible dès votre inscription jusqu'à la clôture.
2. **Workflow d'appel strictement conforme** au fichier généré lors de votre inscription : toute modification entraîne la disqualification.
3. **Branche `main` protégée** : le merge est bloqué si le Quality Gate est rouge.
4. **Minimum de 20 commits** sur la nuit.
5. **Scan sur l'intégralité du code** : aucune exclusion de fichiers dans SonarCloud.
6. **Token SonarCloud propre à l'équipe** (voir [Procédure SonarCloud](#-procédure-sonarcloud-obligatoire)).
7. **Empreinte d'identité** générée à l'inscription et embarquée dans votre workflow : elle lie votre équipe à votre repository.

💡 **Astuce** : commencez dès le premier commit avec des garde-fous stricts (lint, tests, gate). Un projet propre dès le départ a une trajectoire plus lisible.

---

## 🛠️ Stack conseillée

Notre workflow détecte automatiquement votre stack et lance les tests correspondants. Trois familles sont supportées :

| Stack                                       | Tests                         | Rapport de couverture pour SonarCloud |
| ------------------------------------------- | ----------------------------- | ------------------------------------- |
| **Java** (Maven ou Gradle, ex. Spring Boot) | `mvn test` / `./gradlew test` | JaCoCo XML (généré automatiquement)   |
| **JavaScript / TypeScript** (Node.js)       | Vitest                        | LCOV via `@vitest/coverage-v8`        |
| **Python**                                  | `pytest`                      | Cobertura XML via `pytest-cov`        |

### JavaScript / TypeScript avec Vitest

Ajoutez `@vitest/coverage-v8` dans vos `devDependencies` **à la même version que Vitest** :

```json
{
  "devDependencies": {
    "vitest": "^2.1.0",
    "@vitest/coverage-v8": "^2.1.0"
  }
}
```

Le workflow ajoute automatiquement les options de couverture au script `test` et transmet le rapport LCOV à SonarCloud. **Sans rapport généré, SonarCloud ne peut pas calculer votre couverture.**

### Python avec pytest

Installez `pytest-cov` et générez un rapport Cobertura :

```bash
pip install pytest-cov
pytest --cov=. --cov-report=xml:coverage.xml
```

### Java avec Maven / Gradle

JaCoCo est intégré : le workflow génère le rapport XML automatiquement lors du build.

---

## 🔑 Procédure SonarCloud (obligatoire)

Votre workflow lance un scan SonarCloud à chaque push, authentifié par **votre** token. Voici la procédure complète, étape par étape, avec les liens directs :

### 1. Créer un compte SonarCloud

Rendez-vous sur [sonarcloud.io/login](https://sonarcloud.io/login) et connectez-vous **avec votre compte GitHub** (gratuit).

### 2. Importer votre repository (une seule personne par équipe)

⚠️ **Seul le propriétaire du repository GitHub effectue cette étape.**

- Dans SonarCloud, choisissez **« Import repository from GitHub »** et sélectionnez votre repo.
- Notez la **clé de votre organisation** : elle apparaît dans l'URL (`sonarcloud.io/VOTRE-CLE`).
- 🔗 Retrouvez-la à tout moment ici : [Liste de vos organisations SonarCloud](https://sonarcloud.io/account/organizations) (colonne « key »).
- ⚠️ Ce n'est pas forcément votre login GitHub (SonarCloud peut utiliser votre display name) — reportez la valeur exacte de l'URL.

### 3. Générer un access token

- Allez sur [My account → Access tokens](https://sonarcloud.io/account/access-tokens).
- Cliquez sur **« Generate token »**, donnez-lui un nom (ex. `nuitdelinfo2026`), copiez la valeur générée.

### 4. Enregistrer le token dans GitHub

Dans votre repository GitHub :

```
Settings → Secrets and variables → Actions → New repository secret
```

- Nom : **`SONAR_TOKEN`**
- Valeur : le token copié à l'étape 3

⚠️ Ne le partagez jamais, ne le committez jamais dans le code.

### 5. Déclarer votre organisation dans l'inscription

Ouvrez l'[issue d'inscription](https://github.com/Haingue/nuitdelinfo2026/issues/new?template=inscription.yml) et remplissez :

| Champ | Valeur |
| ----- | ------ |
| Titre / Nom de votre équipe | nom de votre équipe |
| URL de votre repository GitHub public | `https://github.com/...` |
| Clé de votre organisation SonarCloud | la clé notée à l'étape 2 |

Cochez la case de confirmation.

---

### 🔗 Récapitulatif des liens utiles

| Action | Lien |
| ------ | ---- |
| Se connecter / créer un compte SonarCloud | [sonarcloud.io/login](https://sonarcloud.io/login) |
| Voir mes organisations SonarCloud | [sonarcloud.io/account/organizations](https://sonarcloud.io/account/organizations) |
| Générer un access token | [sonarcloud.io/account/access-tokens](https://sonarcloud.io/account/access-tokens) |
| S'inscrire au défi (issue) | [github.com/Haingue/nuitdelinfo2026/issues/new](https://github.com/Haingue/nuitdelinfo2026/issues/new?template=inscription.yml) |
| Leaderboard en direct | [haingue.github.io/nuitdelinfo2026](https://haingue.github.io/nuitdelinfo2026/) |

> 💡 Rien d'autre à configurer : la clé de projet et les exclusions sont déduites automatiquement par le workflow Toyota.
>
> 👥 **Travail en équipe** : les autres membres sont ajoutés comme **collaborateurs** du repo GitHub (`Settings → Collaborators`). Le scoring analyse les commits de toute l'équipe.

---

## 📊 Détails du scoring

### Qualité à la livraison (60 pts)

- **Quality Gate (20 pts)** : SonarCloud Quality Gate vert sur le dernier scan de `main`.
- **Maintenabilité (15 pts)** : note SonarCloud `sqale_rating` (dette technique), normalisée de 1.0 (A) à 5.0 (E) → A = 15, B = 10, C = 5, D/E = 0.
- **Sécurité (10 pts)** : note SonarCloud sécurité → A = 10, B = 6, C = 3, D/E = 0.
- **Couverture (10 pts)** : couverture SonarCloud proportionnelle jusqu'à 60 % (≥ 60 % = 10 pts). Les tests exécutés par la CI servent de garde-fou mais ne rapportent pas de points.
- **Dépendances (5 pts)** : zéro vulnérabilité critique ou haute détectée dans l'audit des dépendances au dernier scan.

### Kaizen — trajectoire (40 pts)

- **Pente de progression (20 pts)** : progression mesurée entre votre **premier scan Sonar réel** de la nuit et le dernier batch, répartie sur 5 critères : qualité globale (8 pts), couverture gagnée (4 pts), dette technique réduite (3 pts), code smells éliminés (3 pts), lignes de code ajoutées (2 pts). Plus vous progressez sur chaque critère, plus vous marquez.
- **Résilience / Jidoka (10 pts)** : chaque fois qu'un Quality Gate passé au rouge est ramené au vert, vous marquez des points.
- **Heijunka (10 pts)** : régularité de la distribution de vos commits sur les 8 heures de la nuit. Un rythme constant vaut mieux qu'un pic final.

### Bonus & malus

- **+5 pts** : aucun Quality Gate rouge n'est resté bloqué plus de 30 minutes consécutives.
- **+3 pts** : une régression détectée au scan N est corrigée au scan N+1 (commit suivant).
- **−5 pts** : le dernier scan de la nuit est en régression par rapport au scan précédent.
- **−10 pts** : Quality Gate rouge au dernier scan de la nuit.
- **−50 pts** : projet hors sujet du thème général annoncé pour cette édition.

---

## 🤝 L'esprit du défi

Ce défi ne récompense pas la vitesse brute ni le volume de code. Il récompense la **discipline de production** : détecter tôt, corriger vite, ne jamais laisser la ligne se dégrader, progresser à chaque itération.

Ce sont exactement les principes que nous appliquons chaque jour chez Toyota. Cette nuit, c'est votre tour.

**Bonne nuit. Bonne production. 頑張って !**

---

## 📄 Licence

Copyright © 2026 Fabien Haingue

Ce projet est distribué sous licence [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0).
Vous êtes libre d'utiliser, modifier et redistribuer ce code, à condition que toute version
modifiée — y compris hébergée en tant que service web — soit publiée sous la même licence.
