/* tft-record — logique de l'interface. Les données viennent de app.py via window.pywebview.api. */
"use strict";
window.__erreurs = [];
window.addEventListener("error", (e) => window.__erreurs.push(e.message + " @" + e.lineno));
window.addEventListener("unhandledrejection", (e) => window.__erreurs.push("promesse : " + (e.reason && e.reason.message || e.reason)));

const $ = (s) => document.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const classeStyle = (s) => "style-" + String(s || "").replace(/\s+/g, "-");
const badgeStyle = (s) => s ? `<span class="badge-style ${classeStyle(s)}">${esc(s)}</span>` : "";
const CATEGORIES = ["Combat", "Économie", "Niveaux", "Rolls", "Objets", "Unités", "Compo", "Duo"];
const NOTE = { vert: ["✓", "bon"], orange: ["!", "à améliorer"], rouge: ["✕", "erreur"] };

const app = {
  api: null,
  etat: {},
  partieOuverte: null,
  icones: {},
  compos: null,
  filtreStyle: "Tous",
  fiches: [],       // compos affichées dans les tableaux, pour ouvrir leur fiche au clic

  // ---------------- Fiche d'une compo ----------------
  ouvrirFiche(i) {
    const c = this.fiches[i];
    if (!c) return;
    const desc = this.compos && this.compos.descriptions ? this.compos.descriptions[c.style] : "";
    const f = this.compos && this.compos.fenetres ? this.compos.fenetres[c.style] : null;
    const plateau = c.plateau || [];
    $("#fiche-contenu").innerHTML = `
      <div class="fiche-tete">
        <div><div class="surtitre">Fiche compo · ${c.plateaux} plateaux analysés</div>
          <h2 style="margin-top:4px">${esc(c.nom)}</h2>
          <div style="margin-top:8px">${badgeStyle(c.style)} <span class="discret">${esc(desc || "")}${f ? ` Gros roll : ${f[0]} à ${f[1]}, niveau ${f[2]}.` : ""}</span></div></div>
        <button class="fermer-fiche" onclick="app.fermerFiche()" title="Fermer">✕</button>
      </div>
      <div class="fiche-stats">
        <div><b>${c.place_moy.toFixed(2)}</b><span>Place moyenne</span></div>
        <div><b>${Math.round(c.top4)} %</b><span>Top 4</span></div>
        ${c.niveau_moy ? `<div><b>${c.niveau_moy}</b><span>Niveau final moyen</span></div>` : ""}
      </div>
      ${placementHtml(c, "fiche")}
      ${c.niveaux && c.niveaux.length ? `
      <h3>Comment y aller, niveau par niveau</h3>
      ${niveauxHtml(c.niveaux)}
      <p class="discret petit" style="margin:8px 0 22px">Niveaux du début : estimation tft-record (unités pas chères qui partagent les traits de la compo,
        d'après les traits déduits des plateaux de l'API). Les derniers niveaux reprennent le plateau final des joueurs.
        Prenez ce qui sort dans votre boutique en suivant ces traits.</p>` : ""}
      ${augmentsHtml(c.augments)}
      <h3>Unités à jouer</h3>
      ${plateau.length ? `<div class="fiche-unites">${plateau.map((u) => `
        <div class="fiche-unite ${u.carry ? "carry" : ""}">${champ(u, "grand")}
          <div><div class="nom">${esc(u.nom)} ${u.carry ? `<span class="etiquette stage" style="vertical-align:middle">Carry</span>` : ""}</div>
            ${traitsUnite(u)}
            <div class="details">${u.cout} PO · dans ${u.part} % des plateaux · ${u.etoiles.toFixed(1).replace(".", ",")} ★ en moyenne</div>
            <div class="objets">${u.objets.length ? "Objets : " + esc(u.objets.join(", ")) : `<span class="discret">Pas d'objet habituel</span>`}</div></div>
        </div>`).join("")}</div>`
        : `<p class="discret">Détail des unités indisponible : les stats de la méta se mettent à jour à l'ouverture de l'application.</p>`}
      <p class="discret petit" style="margin-top:16px">Unités présentes dans au moins 25 % des plateaux finaux de cette compo, carrys en premier.
        Ce sont les plateaux de fin de partie : en début de partie, jouez les unités les moins chères qui partagent les mêmes traits.</p>`;
    $("#fiche").classList.remove("cache");
  },
  fermerFiche() { $("#fiche").classList.add("cache"); },

  fermer() {
    const e = this.etat || {};
    const enCours = e.etat === "analyse" || Object.keys(e.analyses || {}).length;
    if (enCours && !confirm("Une analyse est en cours. Si vous fermez maintenant, elle reprendra au prochain démarrage de tft-record.\n\nFermer quand même ?")) return;
    if (e.etat === "enregistrement" && !confirm("Une partie est en cours d'enregistrement. Fermer quand même ?")) return;
    this.api.fermer();
  },

  async demarrer() {
    this.api = window.pywebview.api;
    this.api.champions().then((c) => { this.champions = c.champions; this.deblocages = c.deblocages; });
    document.addEventListener("keydown", (e) => {
      const ouvert = this.revoir && $("#onglet-revoir") && !$("#onglet-revoir").classList.contains("cache")
        && $("#page-analyse").classList.contains("visible");
      if (!ouvert || e.target.tagName === "INPUT" && e.target.type !== "range") return;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        this.revoirAller(this.revoir.i + (e.key === "ArrowLeft" ? -1 : 1));
      }
    });
    document.querySelectorAll(".nav a").forEach((a) => a.addEventListener("click", () => this.page(a.dataset.page)));
    this.icones = await this.api.icones_objets();
    await this.rafraichir();
    await this.chargerAccueil();
    setInterval(() => this.rafraichir(), 1500);
  },

  page(nom) {
    document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("actif", a.dataset.page === nom));
    document.querySelectorAll(".page").forEach((p) => p.classList.toggle("visible", p.id === "page-" + nom));
    if (nom === "accueil") this.chargerAccueil();
    if (nom === "historique") this.chargerHistorique();
    if (nom === "meta") this.chargerMeta();
    if (nom === "reglages") this.chargerReglages();
    if (nom === "profil") this.chargerProfil();
    if (nom === "preparer") this.chargerPreparer();
    if (nom === "analyse" && !this.partieOuverte) this.ouvrirDernière();
  },

  // ---------------- État de l'enregistreur ----------------
  async rafraichir() {
    const e = await this.api.etat();
    // Une partie commence : on affiche la Méta (stats générales, rien n'est lu dans la partie en cours).
    if (e.etat === "enregistrement" && this.etat.etat && this.etat.etat !== "enregistrement") this.page("meta");
    // La partie vient de finir : on montre tout de suite l'analyse automatique en cours (avec sa progression).
    const auto = e.etat === "analyse" && e.analyse && e.analyse.partie;
    const avant = this.etat;
    this.etat = e;
    if (auto && !(avant.etat === "analyse" && avant.analyse && avant.analyse.partie === auto)) this.ouvrirAnalyse(auto);
    const textes = {
      arrete: ["Enregistreur arrêté", "Cliquez sur Démarrer pour enregistrer vos prochaines parties.", "", "Arrêté"],
      jeu_ferme: ["En attente de TFT", "Lancez TFT : l'enregistrement démarre tout seul dès qu'une partie commence.", "attente", "En attente de TFT"],
      attente_partie: ["Prêt, en attente d'une partie", "Les menus et le salon ne sont pas enregistrés, seulement les parties.", "attente", "Prêt"],
      enregistrement: ["Enregistrement en cours", `Stage ${e.stage || "…"} · ${e.captures} captures`, "enregistrement", `Enregistrement · ${e.stage || "…"}`],
      analyse: ["Analyse de la partie…", e.analyse ? `${e.analyse.fait} / ${e.analyse.total} captures lues` : "", "analyse", "Analyse en cours"],
    };
    const [titre, detail, classe, court] = textes[e.etat] || textes.arrete;
    $("#hero-titre").textContent = titre;
    $("#hero-detail").textContent = detail;
    $("#hero-anneau").className = "hero-anneau " + (e.etat === "arrete" ? "arrete" : e.etat === "enregistrement" ? "enregistrement" : "");
    const barre = $("#barre-etat");
    barre.className = "barre-etat " + classe;
    barre.querySelector("span").textContent = court;
    const btn = $("#btn-enregistreur");
    btn.textContent = e.etat === "arrete" ? "Démarrer l'enregistrement" : "Arrêter l'enregistrement";
    btn.classList.toggle("arret", e.etat !== "arrete");
    $("#journal").innerHTML = (e.journal || []).slice().reverse().map((l) => `<div>${esc(l)}</div>`).join("") || "<div>—</div>";
    // Progression d'une analyse affichée à l'écran
    const enCours = this.partieOuverte && (e.analyses[this.partieOuverte] ||
      (e.analyse && e.analyse.partie === this.partieOuverte ? e.analyse : null));
    if (enCours && $("#jauge-analyse")) {
      $("#jauge-analyse").style.width = Math.round(100 * enCours.fait / Math.max(1, enCours.total)) + "%";
      $("#texte-analyse").textContent = `${enCours.fait} / ${enCours.total} captures lues`;
    }
    if (e.profil) $("#profil-maj").textContent = $("#duo-maj").textContent = "Mise à jour : " + e.profil;
    if (e.stats) {
      const prog = $("#meta-progression");
      prog.classList.toggle("cache", !e.stats.en_cours && !e.stats.lignes.length);
      prog.innerHTML = e.stats.lignes.map(esc).join("<br>");
    }
  },

  async basculerEnregistreur() {
    if (this.etat.etat === "arrete") await this.api.demarrer(); else await this.api.arreter();
    setTimeout(() => this.rafraichir(), 300);
  },

  // Appelé par app.py
  analyseTerminee(partie, automatique) {
    if (automatique || this.partieOuverte === partie) this.ouvrirAnalyse(partie);
    this.chargerAccueil();
  },
  statsTerminees() { this.compos = null; this.chargerMeta(); },
  profilTermine(res) {
    this.chargerProfil();
    if (!$("#histo-duo").classList.contains("cache")) this.chargerDuo();
    if (res !== "ok") { $("#profil-maj").textContent = res; $("#duo-maj").textContent = res; }
  },

  // ---------------- Préparer ----------------
  async chargerPreparer(choix) {
    const c = await this.chargerCompos();
    const liste = (c.donnees && c.donnees.compos) || [];
    if (!liste.length) {
      $("#preparer").innerHTML = `<div class="vide-etat">Pas encore de statistiques : mettez-les à jour dans l'onglet Méta.</div>`;
      return;
    }
    if (!this.recettesObjets) this.recettesObjets = await this.api.recettes();
    const profil = await this.api.profil();
    if (!choix) {   // par défaut : votre compo qui marche le mieux, sinon la meilleure de la méta
      const miennes = (profil.compos || []).filter((m) => liste.some((x) => x.nom === m.nom)).sort((a, b) => a.place_moy - b.place_moy);
      choix = this.compoPreparee || (miennes[0] && miennes[0].nom) || liste[0].nom;
    }
    this.compoPreparee = choix;
    const sel = $("#choix-compo");
    sel.innerHTML = liste.map((x) => `<option value="${esc(x.nom)}" ${x.nom === choix ? "selected" : ""}>${esc(x.nom)} · ${x.style} · ${x.place_moy.toFixed(2)}</option>`).join("");
    const compo = liste.find((x) => x.nom === choix) || liste[0];
    const i = this.fiches.length;
    this.fiches.push(compo);
    const fen = c.fenetres[compo.style], reperes = c.reperes[compo.style] || {};
    // Ordre d'achat : les unités qui arrivent à chaque niveau.
    const deja = new Set();
    const etapes = (compo.niveaux || []).map((e) => {
      const nouvelles = e.unites.filter((u) => !deja.has(u.id));
      e.unites.forEach((u) => deja.add(u.id));
      return { niveau: e.niveau, nouvelles, traits: e.traits };
    }).filter((e) => e.nouvelles.length);
    const porteurs = (compo.plateau || []).filter((u) => u.objets && u.objets.length).slice(0, 3);
    const vigilance = ((profil.progression && profil.progression.recurrentes) || []).slice(0, 3);
    $("#preparer").innerHTML = `
      <div class="carte ref-compo">
        <div><div class="surtitre">Compo choisie</div><h3>${esc(compo.nom)}</h3>
          <div>${badgeStyle(compo.style)} <span class="discret">place moyenne ${compo.place_moy.toFixed(2)} · top 4 ${Math.round(compo.top4)} % · ${esc(c.descriptions[compo.style])}</span></div></div>
        <button class="btn-secondaire" onclick="app.ouvrirFiche(${i})">Voir la fiche</button>
      </div>
      <div class="plan">
        <div>
          <div class="section-titre"><h2><span class="num">1</span>Ordre d'achat</h2><span class="discret">les unités à ajouter à chaque niveau</span></div>
          <div class="niveaux">${etapes.map((e) => `<div class="niveau-ligne">
            <div class="niveau-num"><div class="hex">${e.niveau}</div><span>niveau</span>${reperes[e.niveau] ? `<small>vers ${esc(reperes[e.niveau])}</small>` : ""}</div>
            <div><div class="niveau-unites">${e.nouvelles.map((u) => `<div class="niveau-unite">${champ(u, "moyen")}<div class="nom">${esc(u.nom)}</div>${traitsUnite(u)}</div>`).join("")}</div>
              <div class="niveau-traits">${e.traits.map(([t, n]) => `<span class="etiquette">${esc(t)} ${n}</span>`).join("")}</div></div></div>`).join("")}</div>
        </div>
        <div>
          <div class="section-titre"><h2><span class="num">2</span>Objets à viser</h2></div>
          ${porteurs.map((u) => `<div class="carte porteur">
            <div style="display:flex;gap:12px;align-items:center;margin-bottom:8px">${champ(u, "moyen")}<b style="color:var(--or-clair)">${esc(u.nom)}</b>
              ${u.carry ? `<span class="etiquette stage">Carry</span>` : ""}</div>
            ${u.objets.map((o) => `<div class="objet-recette"><b>${esc(o)}</b><span class="discret">${esc((this.recettesObjets[o] || []).join(" + "))}</span></div>`).join("")}
          </div>`).join("") || `<span class="discret">Pas d'objets habituels connus.</span>`}
          <div class="section-titre"><h2><span class="num">3</span>Or et niveaux</h2></div>
          <div class="carte">
            <div class="frise-niveaux">${Object.entries(reperes).map(([n, s]) => `<div><b>${n}</b><span>${esc(s)}</span></div>`).join("")}</div>
            <p style="margin:12px 0 0">Gros roll : <b style="color:var(--or-clair)">de ${esc(fen[0])} à ${esc(fen[1])}, niveau ${esc(fen[2])}</b>.
              Arrivez-y avec 50 PO ou plus. Avant, gardez 50 PO pour les intérêts, sauf sous 40 PV.</p>
          </div>
          <div class="section-titre"><h2><span class="num">4</span>Vos points de vigilance</h2></div>
          <div class="carte">${vigilance.length ? vigilance.map((e) => `<div class="vigilance">
              <div><span class="etiquette">${esc(e.categorie)}</span> <b>${esc(e.titre)}</b> <span class="discret petit">(${e.parties} partie${e.parties > 1 ? "s" : ""})</span></div>
              ${e.correction ? `<div class="discret">${esc(e.correction)}</div>` : ""}</div>`).join("")
            : `<span class="discret">Rien encore : jouez quelques parties avec l'enregistreur lancé.</span>`}</div>
        </div>
      </div>
      <div class="section-titre"><h2><span class="num">5</span>Placement</h2><span class="discret">où poser vos unités, niveau par niveau</span></div>
      ${placementHtml(compo, "preparer")}
      <p class="discret petit" style="margin-top:18px">À lire avant la partie. tft-record n'affiche rien pendant la partie (règles de Riot).</p>`;
  },

  // ---------------- Profil ----------------
  async majProfil() {
    await this.api.maj_profil();
    this.rafraichir();
  },

  async chargerProfil() {
    await this.chargerCompos();   // pour ouvrir la fiche méta d'une compo
    const p = await this.api.profil(this.filtreProfil || "Classées");
    $("#profil-joueur").textContent = p.joueur || "Votre profil";
    const filtres = (p.nb_files ? `<div class="filtres" style="margin-bottom:18px">${["Classées", "Normales", "Double Up"].map((f) =>
      `<button class="filtre ${f === p.filtre ? "actif" : ""}" onclick="app.filtreProfil='${f}';app.chargerProfil()">${f} <span class="discret">${p.nb_files[f]}</span></button>`).join("")}</div>` : "");
    const duo = p.filtre === "Double Up";
    const top = duo ? "Top 2" : "Top 4";
    if (!p.en_cours) $("#profil-maj").textContent = p.maj ? "Parties lues le " + p.maj : "";
    const g = p.global;
    const tuile = (val, lib, sous) => `<div class="carte tuile"><b>${val}</b><span>${lib}</span>${sous ? `<small>${sous}</small>` : ""}</div>`;
    const prog = p.progression;
    $("#profil").innerHTML = filtres + `
      ${g ? `
      <div class="tuiles">
        ${tuile(g.n, "Parties ce set", p.filtre.toLowerCase())}
        ${tuile(g.place_moy.toFixed(2).replace(".", ","), duo ? "Place d'équipe moyenne" : "Place moyenne", duo ? "sur 4 équipes" : "")}
        ${tuile(g.top4 + " %", duo ? "Top 2 (victoire)" : "Top 4", "")}
        ${tuile(g.victoires, duo ? "1res places d'équipe" : "Victoires", "")}
      </div>
      <div class="section-titre"><h2>${duo ? "Vos dernières places d'équipe" : "Vos dernières places"}</h2><span class="discret">de la plus ancienne à la plus récente</span></div>
      <div class="suite-places">${p.dernieres.map((d) => `<div title="${esc(d.date)} · ${esc(d.file)}">${placeHex(d.placement, true)}<small>${esc(d.date.slice(0, 5))}</small></div>`).join("")}</div>
      <div class="section-titre"><h2>Vos compos</h2><span class="discret">regroupées sur la compo méta la plus proche · cliquez pour voir la fiche</span></div>
      ${tableMesCompos(p.compos, duo)}
      ${duo && p.partenaires.length ? `<div class="section-titre"><h2>Vos partenaires</h2></div>
      <table class="table"><thead><tr><th>Partenaire</th><th>Parties</th><th>Place d'équipe moy.</th><th>Top 2</th></tr></thead><tbody>
        ${p.partenaires.map((x) => `<tr><td><b>${esc(x.nom)}</b></td><td>${x.n}</td><td>${x.place_moy.toFixed(2)}</td>
          <td><span class="barre-top4"><i style="width:${x.top4}%"></i></span>${x.top4} %</td></tr>`).join("")}</tbody></table>` : ""}
      <div class="section-titre"><h2>Par style de jeu</h2></div>
      <table class="table"><thead><tr><th>Style</th><th>Parties</th><th>Place moy.</th><th>${top}</th></tr></thead><tbody>
        ${p.styles.map((s) => `<tr><td>${badgeStyle(s.style)}</td><td>${s.n}</td><td>${s.place_moy.toFixed(2)}</td>
          <td><span class="barre-top4"><i style="width:${s.top4}%"></i></span>${s.top4} %</td></tr>`).join("")}
      </tbody></table>`
      : `<div class="vide-etat">${p.nb_files && p.nb_files[p.filtre] === 0 ? "Aucune partie de ce type ce set."
          : "Vos 60 dernières parties sont lues dans l'API Riot à chaque ouverture de l'application (classées, normales et Double Up, set actuel), même celles qui n'ont pas été enregistrées."}</div>`}
      <div class="section-titre"><h2>Votre progression</h2><span class="discret">${prog.nb} partie${prog.nb > 1 ? "s" : ""} enregistrée${prog.nb > 1 ? "s" : ""} et analysée${prog.nb > 1 ? "s" : ""}</span></div>
      ${prog.nb ? `
      <div class="carte"><h3>Erreurs qui reviennent</h3>
        ${prog.recurrentes.length ? prog.recurrentes.map((e) => `<div class="recurrente">
          <span class="note ${e.gravite === 2 ? "rouge" : "orange"}"><b>${e.gravite === 2 ? "✕" : "!"}</b>${e.parties} partie${e.parties > 1 ? "s" : ""} sur ${prog.nb}</span>
          <span class="etiquette">${esc(e.categorie)}</span><span>${esc(e.titre)}</span></div>`).join("")
          : `<span class="note vert"><b>✓</b>aucune erreur qui revient</span>`}
        ${prog.nb < 3 ? `<p class="discret petit" style="margin:10px 0 0">Avec plus de parties analysées, seules les erreurs qui reviennent vraiment resteront ici.</p>` : ""}
      </div>
      <table class="table" style="margin-top:14px"><thead><tr><th>Partie</th><th>Place</th><th>Compo</th><th>Notes</th><th>Axe de progrès</th></tr></thead><tbody>
        ${prog.parties.slice().reverse().map((r) => `<tr><td class="discret">${esc(r.date)}</td><td>${placeHex(r.placement, true)}</td>
          <td>${esc(r.compo || "—")} ${badgeStyle(r.style)}</td><td><div class="points">${notesHtml(r.notes, false)}</div></td>
          <td class="discret">${esc(r.axe || "—")}</td></tr>`).join("")}
      </tbody></table>` : `<div class="vide-etat">Pas encore de partie analysée : jouez avec l'enregistreur lancé.</div>`}`;
  },

  // ---------------- Double Up ----------------
  async chargerDuo() {
    const d = await this.api.double_up();
    $("#duo-maj").textContent = d.en_cours ? "Mise à jour : " + d.en_cours : d.maj ? "Parties lues le " + d.maj : "";
    const compo = (j) => `<div class="nom-compo" style="margin-bottom:8px">${esc((j.traits || []).join(" · ") || "Compo inconnue")}${j.carry ? " — " + esc(j.carry) : ""}</div>${champsHtml(j.unites)}`;
    const enregistrees = (await this.api.parties()).filter((p) => p.file === "Double Up");
    $("#duo").innerHTML = (enregistrees.length ? `<div class="section-titre" style="margin-top:0"><h2>Parties Double Up enregistrées</h2><span class="discret">cliquez pour ouvrir l'analyse</span></div>
      <div class="liste-parties">${partiesHtml(enregistrees)}</div>
      <div class="section-titre"><h2>Compos jouées en Double Up</h2></div>` : "") + (d.parties.length ? `
      <p class="discret" style="margin-top:0">Les compos jouées par vous et votre partenaire à chaque partie Double Up (lues dans l'API Riot).
        Les statistiques sont dans Profil → Double Up.</p>
      <table class="table"><thead><tr><th>Partie</th><th>Équipe</th><th>Votre compo</th><th>Compo du partenaire</th><th>En commun</th></tr></thead><tbody>
        ${d.parties.map((p) => `<tr><td class="discret">${esc(p.date)}</td><td>${placeHex(p.equipe_place, true)}</td>
          <td>${compo(p)}<div class="discret petit" style="margin-top:6px">Vous : ${p.placement}e ${badgeStyle(p.style)}</div></td>
          <td>${p.partenaire ? compo(p.partenaire) + `<div class="discret petit" style="margin-top:6px">${esc(p.partenaire.nom)} : ${p.partenaire.placement}e</div>` : "—"}</td>
          <td class="${p.communes.length >= 3 ? "rouge-texte" : "discret"}">${p.communes.length ? esc(p.communes.join(", ")) : "aucune"}</td></tr>`).join("")}
      </tbody></table>`
      : `<div class="vide-etat">Aucune partie Double Up lue ce set. Vos parties sont lues dans l'API Riot à chaque ouverture de l'application et à chaque fin d'enregistrement.</div>`);
  },

  voirPlacement(cle, i) {
    const p = (this.placements || {})[cle];
    if (!p || !p.etapes[i]) return;
    p.i = i;
    document.querySelectorAll(`[data-placement="${cle}"] .etapes-placement .filtre`).forEach((b, j) => b.classList.toggle("actif", j === i));
    $(`#placement-${cle}`).innerHTML = plateauHexHtml(cle);
  },

  // Glisser-déposer d'une unité sur le plateau : échange avec l'unité de la case visée, puis enregistrement.
  glisser(ev, id) { ev.dataTransfer.setData("text/plain", id); ev.dataTransfer.effectAllowed = "move"; },
  async deposer(ev, cle, r, c) {
    ev.preventDefault();
    const p = this.placements[cle], e = p.etapes[p.i];
    const id = ev.dataTransfer.getData("text/plain");
    const u = e.placement.find((x) => x.id === id);
    if (!u || (u.rangee === r && u.colonne === c)) return;
    const autre = e.placement.find((x) => x.rangee === r && x.colonne === c);
    if (autre) { autre.rangee = u.rangee; autre.colonne = u.colonne; }
    u.rangee = r; u.colonne = c;
    e.perso = true;
    if (e.objet) e.objet.placement_perso = true;
    $(`#placement-${cle}`).innerHTML = plateauHexHtml(cle);
    await this.api.enregistrer_placement(p.compo, e.titre, e.placement);
    this.compos = null;   // au prochain chargement, les niveaux reprennent le plateau final
  },
  async reinitialiserPlacement(cle) {
    const p = this.placements[cle], e = p.etapes[p.i];
    await this.api.enregistrer_placement(p.compo, e.titre, null);
    this.compos = null;
    const c = await this.chargerCompos();
    const neuve = c.donnees.compos.find((x) => x.nom === p.compo);
    if (cle === "preparer") return this.chargerPreparer(p.compo);
    if (neuve) { this.fiches.push(neuve); this.ouvrirFiche(this.fiches.length - 1); this.voirPlacement(cle, p.i); }
  },

  async choisirAugment(i) {
    const a = this.analyseOuverte;
    if (!a) return;
    $("#premier-augment").innerHTML = `<p class="discret">Nouvelle analyse avec cet augment…</p>`;
    await this.api.choisir_augment(a.partie, i);
  },

  // ---------------- Accueil ----------------
  async chargerAccueil() {
    const parties = await this.api.parties();
    const derniere = parties.find((p) => p.analysee);
    $("#carte-derniere").innerHTML = derniere ? `
      <h3>Dernière partie analysée</h3>
      <div class="derniere">
        ${placeHex(derniere.placement)}
        <div>
          <div class="nom-compo" style="font-family:var(--titre);font-size:19px;color:var(--or-clair)">${esc(compoTexte(derniere))}</div>
          <div class="discret">${esc(derniere.date)} · ${derniere.duree_min} min ${badgeStyle(derniere.style)}</div>
          <div class="notes">${notesHtml(derniere.notes, true)}</div>
        </div>
      </div>
      ${derniere.axe ? `<div class="axe-mini"><span class="surtitre" style="color:var(--or)">Axe de progrès</span><br>${esc(derniere.axe)}</div>` : ""}
      <div style="margin-top:14px"><button class="btn-secondaire" onclick="app.ouvrirAnalyse('${derniere.nom}')">Voir l'analyse</button></div>`
      : `<h3>Dernière partie</h3><p class="discret">Aucune partie analysée pour l'instant. Jouez une partie avec l'enregistreur actif : l'analyse s'affichera ici à la fin.</p>`;
    const c = await this.chargerCompos();
    const top = c && c.donnees ? c.donnees.compos.slice(0, 5) : [];
    $("#carte-meta").innerHTML = `<h3>Top 5 de la méta</h3>` + (top.length ? `<div class="meta-mini">${top.map((x, i) => `
      <div class="meta-ligne"><span class="rang">${i + 1}</span><span>${esc(x.nom)}</span>${badgeStyle(x.style)}
      <span class="discret">${x.place_moy.toFixed(2)}</span></div>`).join("")}</div>
      <p class="discret petit" style="margin:10px 0 0">${esc(c.donnees.periode || "")} · place moyenne</p>`
      : `<p class="discret">Pas encore de statistiques : elles se calculent automatiquement à l'ouverture de l'application (clé API Riot nécessaire).</p>`);
  },

  // ---------------- Historique ----------------
  ongletHistorique(nom) {
    document.querySelectorAll("[data-histo]").forEach((b) => b.classList.toggle("actif", b.dataset.histo === nom));
    ["parties", "duo"].forEach((o) => $("#histo-" + o).classList.toggle("cache", nom !== o));
    if (nom === "duo") this.chargerDuo();
  },

  async chargerHistorique() {
    const toutes = await this.api.parties();
    const parties = toutes.filter((p) => p.file !== "Double Up");
    const n = (f) => toutes.filter((p) => p.file === f).length;
    $("#histo-compteurs").innerHTML = `${n("Classée")} classée${n("Classée") > 1 ? "s" : ""} · ${n("Normale")} normale${n("Normale") > 1 ? "s" : ""} · ${n("Double Up")} Double Up`;
    $("#liste-parties").innerHTML = parties.length ? partiesHtml(parties)
      : `<div class="vide-etat">Aucune partie classée ou normale enregistrée pour l'instant.</div>`;
    if (!$("#histo-duo").classList.contains("cache")) this.chargerDuo();
  },

  // ---------------- Analyse ----------------
  async ouvrirDernière() {
    const parties = await this.api.parties();
    const p = parties.find((x) => x.analysee) || parties[0];
    if (p) this.ouvrirAnalyse(p.nom);
    else $("#analyse").innerHTML = `<div class="vide-etat">Aucune partie enregistrée pour l'instant.</div>`;
  },

  async ouvrirAnalyse(nom, refaire) {
    this.partieOuverte = nom;
    document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("actif", a.dataset.page === "analyse"));
    document.querySelectorAll(".page").forEach((p) => p.classList.toggle("visible", p.id === "page-analyse"));
    const a = refaire ? null : await this.api.analyse(nom);
    if (a) return this.afficherAnalyse(a);
    $("#analyse").innerHTML = `<div class="chargement">
      <div class="hex-grand"><img src="logo.png" style="width:90px" alt=""></div>
      <h2 style="margin-top:14px">Analyse de la partie…</h2>
      <p class="discret">Lecture de chaque capture (or, niveau, PV, objets), puis recherche de la partie dans l'API Riot.<br>
      Environ une minute ; les fois suivantes, c'est instantané.</p>
      <div class="jauge"><i id="jauge-analyse" style="width:0"></i></div><div id="texte-analyse" class="discret petit"></div></div>`;
    const enregistrementEnCours = this.etat.partie === nom && this.etat.etat === "enregistrement";
    if (enregistrementEnCours) {
      $("#analyse").innerHTML = `<div class="vide-etat">Cette partie est en cours d'enregistrement : l'analyse s'affichera à la fin.</div>`;
      return;
    }
    // Déjà en cours d'analyse (automatique en fin de partie, ou reprise au démarrage) : on suit sa progression.
    const auto = this.etat.etat === "analyse" && this.etat.analyse && this.etat.analyse.partie === nom;
    if (!refaire && (auto || (this.etat.analyses && this.etat.analyses[nom]))) return;
    await this.api.analyser(nom, !!refaire);
  },

  afficherAnalyse(a) {
    this.analyseOuverte = a;
    this.revoir = null;
    const r = a.riot;
    const erreurs = a.constats.filter((c) => c.gravite > 0).sort((x, y) => y.gravite - x.gravite);
    const forts = a.constats.filter((c) => c.gravite === 0);
    const titre = r ? r.traits.slice(0, 2).join(" · ") : "Partie du " + a.date;
    $("#analyse").innerHTML = `
      <div class="analyse-entete">
        ${a.duo ? placeHex(a.duo.equipe_place).replace("e place", "e équipe") : placeHex(r && r.placement)}
        <div>
          <div class="surtitre">Partie du ${esc(a.date)} · ${a.duree_min} min${r ? " · " + esc(r.file) : ""}${a.duo ? ` · équipe ${a.duo.equipe_place}e sur ${a.duo.nb_equipes}` : ""}</div>
          <h2>${esc(titre)}</h2>
          <div class="infos-ligne">${badgeStyle(a.style)}
            ${r ? `<span>Carry <b style="color:var(--or-clair)">${esc(r.carry)} ${"★".repeat(r.carry_etoiles || 1)}</b>${r.carry_objets.length ? " avec " + esc(r.carry_objets.join(", ")) : ""}</span>` : ""}</div>
        </div>
        <div class="droite">
          <button class="btn-secondaire" onclick="pywebview.api.ouvrir_dossier('${a.partie}')">Captures</button>
          <button class="btn-secondaire" onclick="app.ouvrirAnalyse('${a.partie}', true)">Refaire l'analyse</button>
        </div>
      </div>
      ${a.probleme_riot ? `<div class="avertissement">${esc(a.probleme_riot)} Les analyses qui utilisent l'API (compo, contest) sont absentes ; le style de jeu est supposé « Fast 8 ».</div>` : ""}
      <div class="onglets">
        <button class="onglet actif" data-onglet="resume" onclick="app.onglet('resume')">Résumé</button>
        <button class="onglet" data-onglet="unites" onclick="app.onglet('unites')">Vos unités${a.notes && a.notes["Unités"] ? " " + noteHtml("Unités", a.notes["Unités"], false) : ""}</button>
        <button class="onglet" data-onglet="revoir" onclick="app.onglet('revoir')">Revoir la partie</button>
      </div>
      <div id="onglet-unites" class="cache">${vosUnitesHtml(a.vos_unites, r)}</div>
      <div id="onglet-revoir" class="cache"></div>
      <div id="onglet-resume">
      ${a.axe ? `<div class="axe"><div class="axe-hex hex">1</div><div>
          <div class="surtitre">Votre axe de progrès n°1</div><h3>${esc(a.axe.titre)}</h3>
          <div>${esc(a.axe.correction)}</div></div></div>` : `<div class="axe"><div class="axe-hex hex">✓</div><div><h3>Aucune erreur marquante repérée</h3></div></div>`}
      <div class="bande-notes">${CATEGORIES.filter((c) => c !== "Duo" || a.double_up).map((c) => noteHtml(c, a.notes[c], true)).join("")}</div>
      ${r && r.unites && r.unites.length && r.unites[0].id ? `
        <div class="section-titre"><h2>Votre plateau final</h2><span class="discret">niveau ${r.niveau} · cadre = coût, liseré doré = carry</span></div>
        <div class="plateau-joueur">${r.unites.map((u) => `<div class="unite-joueur">${champ(u, "moyen")}
          <div>${esc(u.nom)}</div><div class="objets-mini">${esc((u.objets || []).join(", "))}</div></div>`).join("")}</div>` : ""}
      ${duoHtml(a.duo)}
      <div class="graphes">
        <div class="carte graphe" id="g-pv"></div><div class="carte graphe" id="g-or"></div><div class="carte graphe" id="g-niveau"></div>
      </div>
      <div class="section-titre"><h2>Ce qui s'est passé</h2><span class="discret">${erreurs.length} point${erreurs.length > 1 ? "s" : ""} à travailler, du plus important au moins important</span></div>
      <div class="constats">${erreurs.map((c, i) => constatHtml(c, i)).join("") || `<div class="vide-etat">Rien à signaler.</div>`}</div>
      ${forts.length ? `<div class="section-titre"><h2>Points forts</h2></div>
        <div class="points-forts">${forts.map((c) => `<div class="point-fort"><b>✓</b><div><b style="color:var(--or-clair);font-size:14px">${esc(c.titre)}</b><br><span class="discret">${esc(c.quoi)}</span></div></div>`).join("")}</div>` : ""}
      ${premierAugmentHtml(a)}
      <div class="section-titre"><h2>Vos composants du début</h2><span class="discret">objets vus sur votre banc pendant les 9 premières minutes</span></div>
      <div class="composants">${a.composants_debut.map((c) => `<div class="composant">${this.icones[c.id] ? `<img src="${this.icones[c.id]}" alt="">` : ""}
          <div>${esc(c.nom)}${c.n > 1 ? " ×" + c.n : ""}<small>${c.vu_a != null ? "dès " + Math.floor(c.vu_a / 60) + " min " + String(c.vu_a % 60).padStart(2, "0") : ""}</small></div></div>`).join("") || `<span class="discret">Aucun composant reconnu.</span>`}</div>
      ${a.compos_conseillees.length ? `<div class="section-titre" style="margin-top:26px"><h2>Compos qui collaient à ces composants${a.premier_augment && a.premier_augment.retenu ? " et à votre 1er augment" : ""}</h2>
          <span class="discret">${esc(a.source_stats || "")}</span></div>${tableCompos(a.compos_conseillees, true)}` : ""}
      <p class="discret petit" style="margin-top:24px">Analyse du ${esc(a.analyse_le)}. Lecture automatique des captures : une erreur de lecture reste possible, vérifiez avec la capture.</p>
      </div>`;

    // Graphiques : un par mesure (jamais deux échelles sur le même graphique)
    const rounds = a.chronologie;
    graphe($("#g-pv"), rounds, { titre: a.double_up ? "Points de vie de l'équipe" : "Points de vie", cle: "pv", min: 0, max: 100, couleur: "#0ac8b9", unite: "PV" });
    graphe($("#g-or"), rounds, { titre: "Or en fin de round", cle: "or", min: 0, max: Math.max(60, ...rounds.map((x) => x.or || 0)),
      couleur: "#c8aa6e", unite: "PO", ref: 50, refTexte: "50 PO = intérêts max" });
    const reperes = Object.entries(a.reperes_niveaux || {}).map(([n, s]) => [Number(n), stageNum(s)]);
    const attendu = rounds.map((x) => { let n = null; reperes.forEach(([niv, s]) => { if (stageNum(x.stage) >= s) n = niv; }); return n; });
    graphe($("#g-niveau"), rounds, { titre: "Niveau", cle: "niveau", min: 1, max: 10, couleur: "#0ac8b9", unite: "", escalier: true,
      serie2: attendu, serie2Texte: "Repère " + a.style, legende1: "Votre niveau" });

    // Captures des constats (chargées après coup)
    erreurs.forEach(async (c, i) => {
      if (!c.capture) return;
      const src = await this.api.image(a.partie, c.capture, 640);
      const el = document.getElementById("capture-" + i);
      if (src && el) {
        el.innerHTML = `<img src="${src}" alt="">`;
        el.onclick = async () => { $("#loupe-img").src = await this.api.image(a.partie, c.capture, 1920); $("#loupe").classList.remove("cache"); };
      }
    });
    document.querySelector("main").scrollTop = 0;
  },

  async onglet(nom) {
    document.querySelectorAll(".onglet").forEach((b) => b.classList.toggle("actif", b.dataset.onglet === nom));
    ["resume", "unites", "revoir"].forEach((o) => $("#onglet-" + o).classList.toggle("cache", nom !== o));
    const r = $("#onglet-revoir");
    if (nom === "revoir" && !r.dataset.fait) {
      r.dataset.fait = "1";
      r.innerHTML = await revoirHtml(this.analyseOuverte);
      if (this.revoir && this.revoir.partie === this.analyseOuverte.partie) this.revoirAller(this.revoir.reperes.length ? Math.min(...this.revoir.reperes.map((x) => x.i)) : 0);
    }
  },

  revoirAller(i) {
    const v = this.revoir;
    if (!v || !$("#revoir-curseur")) return;
    v.i = Math.max(0, Math.min(v.caps.length - 1, i));
    const c = v.caps[v.i];
    $("#revoir-curseur").value = v.i;
    const ici = v.reperes.filter((r) => r.i === v.i).map((r) => `<div><i class="${r.type}"></i>${esc(r.texte)}</div>`).join("");
    $("#revoir-info").innerHTML = `<b>${esc(c.s || "…")}</b> · ${Math.floor(c.t / 60)} min ${String(c.t % 60).padStart(2, "0")} · capture ${v.i + 1}/${v.caps.length}${ici ? `<div class="revoir-ici">${ici}</div>` : ""}`;
    clearTimeout(v.minuteur);
    v.minuteur = setTimeout(async () => {
      const src = await this.api.image(v.partie, c.c, 1280);
      if (src && v.caps[v.i] === c) $("#revoir-image").innerHTML = `<img src="${src}" alt="">`;
    }, 60);
  },

  // ---------------- Méta ----------------
  async chargerCompos() {
    if (!this.compos) this.compos = await this.api.compos();
    return this.compos;
  },

  async chargerMeta() {
    const c = await this.chargerCompos();
    if (!c.donnees) {
      $("#table-meta").innerHTML = `<div class="vide-etat">Pas encore de statistiques : elles se calculent automatiquement à l'ouverture de l'application (10 à 30 min, clé API Riot nécessaire).</div>`;
      return;
    }
    $("#meta-source").textContent = `${c.donnees.compos.length} compos · ${c.donnees.periode || ""}`;
    const styles = ["Tous", "Hyper roll", "Reroll", "Fast 8", "Fast 9", "Fast 10"];
    $("#filtres-styles").innerHTML = styles.map((s) => {
      const n = s === "Tous" ? c.donnees.compos.length : c.donnees.compos.filter((x) => x.style === s).length;
      return `<button class="filtre ${s === this.filtreStyle ? "actif" : ""}" onclick="app.filtreStyle='${s}';app.chargerMeta()">${s} <span class="discret">${n}</span></button>`;
    }).join("");
    const f = this.filtreStyle;
    $("#style-description").innerHTML = f === "Tous" ? "Toutes les compos, classées par place moyenne (plus c'est bas, mieux c'est)."
      : `${esc(c.descriptions[f])} Gros roll habituel : de ${c.fenetres[f][0]} à ${c.fenetres[f][1]}, niveau ${c.fenetres[f][2]}.`;
    // Recherche texte : nom de la compo, traits, unités (accents et majuscules ignorés).
    const simple = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    const q = simple($("#recherche-compo").value.trim());
    const texte = (x) => simple([x.nom, ...(x.traits_fr || []), ...(x.plateau || []).map((u) => u.nom), ...(x.unites || [])].join(" "));
    let liste = c.donnees.compos.filter((x) => (f === "Tous" || x.style === f) && (!q || q.split(/\s+/).every((m) => texte(x).includes(m))));
    // Avec vos unités : compos classées par nombre de vos unités qu'elles utilisent (plateau final + plateaux par niveau).
    const choisies = this.unitesChoisies || new Set();
    if (choisies.size) {
      liste = liste.map((x) => {
        const ids = new Set([...(x.plateau || []).map((u) => u.id), ...(x.niveaux || []).flatMap((e) => e.unites.map((u) => u.id))]);
        return { ...x, correspond: [...choisies].filter((i) => ids.has(i)).length };
      }).filter((x) => x.correspond > 0).sort((a, b) => b.correspond - a.correspond || (b.victoires || 0) - (a.victoires || 0));
    } else if (q) {
      liste = [...liste].sort((a, b) => (b.victoires || 0) - (a.victoires || 0) || a.place_moy - b.place_moy);
    }
    if (q || choisies.size) $("#style-description").innerHTML = choisies.size
      ? "Compos qui utilisent le plus de vos unités, puis du plus haut au plus bas taux de victoire (1re place)."
      : "Résultats classés du plus haut au plus bas taux de victoire (1re place).";
    $("#table-meta").innerHTML = liste.length ? tableCompos(liste, false)
      : `<div class="vide-etat">${q || choisies.size ? "Aucune compo ne correspond à votre recherche." : "Aucune compo de ce style n'est assez jouée en ce moment."}</div>`;
  },

  basculerChoixUnites() {
    const bloc = $("#choix-unites");
    bloc.classList.toggle("cache");
    if (!bloc.classList.contains("cache")) this.dessinerChoixUnites();
  },

  dessinerChoixUnites() {
    const choisies = this.unitesChoisies || (this.unitesChoisies = new Set());
    const parCout = {};
    (this.champions || []).forEach((u) => (parCout[u.cout] = parCout[u.cout] || []).push(u));
    $("#choix-unites").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
        <span>Cliquez sur les unités que vous avez : les compos qui les utilisent le plus remontent en tête.</span>
        <button class="btn-secondaire" onclick="app.unitesChoisies.clear();app.dessinerChoixUnites();app.chargerMeta()">Tout effacer</button></div>
      ${Object.entries(parCout).map(([cout, us]) => `<div class="choix-ligne"><span class="discret petit">${cout} PO</span>
        ${us.map((u) => `<button class="choix-unite ${choisies.has(u.id) ? "choisie" : ""}" onclick="app.choisirUnite('${u.id}')">${champ(u, "")}<small>${esc(u.nom)}</small></button>`).join("")}</div>`).join("")}`;
  },

  choisirUnite(id) {
    const s = this.unitesChoisies;
    if (s.has(id)) s.delete(id); else s.add(id);
    this.dessinerChoixUnites();
    this.chargerMeta();
  },

  async majStats() {
    await this.api.maj_stats();
    this.rafraichir();
  },

  // ---------------- Réglages ----------------
  async chargerReglages() {
    const r = await this.api.reglages();
    $("#r-riotid").value = r.riot_id;
    $("#r-cle").value = "";
    $("#r-cle-etat").textContent = r.cle_presente ? "· présente ✓" : "· absente";
    $("#r-infos").innerHTML = [
      ["Capture toutes les", r.intervalle + " s"], ["Fin de partie après", r.fin_sans_hud + " s sans écran de partie"],
      ["Parties gardées", r.jours + " jours, " + r.max_parties + " au maximum"],
      ["Statistiques", r.stats.nb ? `${r.stats.nb} compos, ${r.stats.periode}` : "aucune"],
    ].map(([a, b]) => `<div><span>${a}</span><span>${esc(b)}</span></div>`).join("");
  },

  async enregistrerReglages() {
    const res = await this.api.enregistrer_reglages($("#r-riotid").value, $("#r-cle").value);
    $("#r-message").textContent = res === "ok" ? "Enregistré ✓" : res;
    this.chargerReglages();
  },
};

// ---------------- Morceaux d'interface ----------------
function stageNum(s) { const [a, b] = String(s).split("-").map(Number); return a * 10 + b; }

function placeHex(place, petite) {
  const cls = "place hex" + (petite ? " petite" : "") + (place && place > 4 ? " bas" : "") + (!place ? " bas" : "");
  return `<div class="${cls}" title="${place ? place + "e place" : "Place inconnue"}">${place || "?"}</div>`;
}

function compoTexte(p) {
  return (p.traits && p.traits.length ? p.traits.join(" · ") : "Compo inconnue") + (p.carry ? " — " + p.carry : "");
}

function noteHtml(cat, note, avecTexte) {
  if (!note) return avecTexte ? `<span class="note vide"><b>–</b>${cat} : non mesuré</span>` : "";
  const [ic, mot] = NOTE[note];
  return avecTexte ? `<span class="note ${note}"><b>${ic}</b>${cat} : ${mot}</span>`
                   : `<span class="note ${note}" title="${cat} : ${mot}" style="padding:2px"><b>${ic}</b></span>`;
}

function notesHtml(notes, avecTexte) {
  return CATEGORIES.filter((c) => notes && notes[c]).map((c) => noteHtml(c, notes[c], avecTexte)).join("");
}

function constatHtml(c, i) {
  return `<div class="constat g${c.gravite}">
    <div>
      <div class="constat-tete">
        <span class="note ${c.gravite === 2 ? "rouge" : "orange"}"><b>${c.gravite === 2 ? "✕" : "!"}</b>${c.gravite === 2 ? "Erreur" : "À améliorer"}</span>
        <span class="etiquette">${esc(c.categorie)}</span>
        ${c.stage ? `<span class="etiquette stage">${esc(c.stage)}</span>` : ""}
        <h4>${esc(c.titre)}</h4>
      </div>
      <div class="bloc"><b>Ce qui s'est passé</b>${esc(c.quoi)}</div>
      ${c.pourquoi ? `<div class="bloc"><b>Pourquoi c'est important</b>${esc(c.pourquoi)}</div>` : ""}
      ${c.correction ? `<div class="bloc faire"><b>À faire la prochaine fois</b>${esc(c.correction)}</div>` : ""}
    </div>
    ${c.capture ? `<div class="capture" id="capture-${i}" title="Agrandir">capture du moment…</div>` : "<div></div>"}
  </div>`;
}

/* Icône d'un champion : cadre coloré selon le coût, étoiles au-dessus, liseré doré pour le carry. */
function champ(u, taille) {
  const et = Math.round(u.etoiles || 1);
  const q = app.deblocages && app.deblocages[u.id];
  return `<div class="champ ${taille || ""} cout-${u.cout || 1} ${u.carry ? "carry" : ""}" title="${esc(u.nom)} (${u.cout} PO)${u.carry ? " · carry" : ""}${q ? " · à débloquer : " + esc(q.condition) : ""}">
    ${et >= 2 ? `<span class="etoiles">${"★".repeat(et)}</span>` : ""}
    ${q ? `<span class="quete" aria-label="à débloquer par une quête">🔒</span>` : ""}
    <img src="champions/${encodeURIComponent(u.id)}.png" alt="" onerror="this.style.visibility='hidden'"></div>`;
}

/* Tableau Méta : les 3 augments les plus adaptés, en icônes (nom et raison au survol). */
function top3AugmentsHtml(aug) {
  const t = (aug && aug.top3) || [];
  if (!t.length) return `<span class="discret">—</span>`;
  return `<div class="top3-augments">${t.map((a) => `<span class="top3-aug" title="${esc(a.nom)} — ${esc(a.raison)}">
    ${a.image ? `<img src="augments/${encodeURIComponent(a.image)}" alt="${esc(a.nom)}" onerror="this.style.visibility='hidden'">` : `<span class="augment-vide"></span>`}</span>`).join("")}</div>`;
}

/* Fiche compo : augments qui vont avec la compo, par catégorie (déduits de leur description officielle). */
function augmentsHtml(aug) {
  if (!aug) return "";
  const groupes = [["traits", "Pour les traits de la compo"], ["objets", "Pour les objets de la compo"], ["style", "Pour ce style de jeu"]]
    .filter(([k]) => aug[k] && aug[k].length);
  if (!groupes.length) return "";
  return `<h3>Augments qui vont avec cette compo</h3>
    <div class="augments">${groupes.map(([k, titre]) => `<div><div class="surtitre" style="margin-bottom:6px">${titre}</div>
      ${aug[k].map((a) => `<div class="augment" title="${esc(a.description)}">
        ${a.image ? `<img src="augments/${encodeURIComponent(a.image)}" alt="" onerror="this.style.visibility='hidden'">` : `<span class="augment-vide"></span>`}
        <div><b>${esc(a.nom)}</b><small>${esc(a.description)}</small></div></div>`).join("")}</div>`).join("")}</div>
    <p class="discret petit" style="margin:6px 0 22px">Choisis d'après la description officielle de chaque augment (liste Data Dragon de Riot).
      L'API Riot ne dit pas quels augments sont pris dans ce set : ce ne sont pas des statistiques de victoire.
      Survolez un augment pour lire sa description entière.</p>`;
}

/* Traits (« famille ») d'une unité, en petit sous son nom. */
function traitsUnite(u) {
  return u.traits && u.traits.length ? `<div class="traits-unite">${u.traits.map((t) => `<span>${esc(t)}</span>`).join("")}</div>` : "";
}

/* Une ligne par niveau : unités à poser (avec leurs traits) et traits actifs visés.
   suivi (facultatif) = progression de la partie : {niveau: {vous, verdict, stage}} pour comparer. */
function niveauxHtml(niveaux, suivi) {
  return `<div class="niveaux">${niveaux.map((e) => {
    const s = suivi && suivi[e.niveau];
    const verdict = !s ? "" : s.verdict === "ok" ? `<span class="note vert"><b>✓</b>dans les clous</span>`
      : s.verdict === "en retard" ? `<span class="note orange"><b>!</b>en retard</span>`
      : `<span class="note vide"><b>–</b>${esc(s.verdict)}</span>`;
    return `<div class="niveau-ligne">
      <div class="niveau-num"><div class="hex">${e.niveau}</div><span>niveau</span>${s && s.stage ? `<small>${esc(s.stage)}</small>` : ""}</div>
      <div>
        <div class="niveau-unites">${e.unites.map((u) => `<div class="niveau-unite">${champ(u, "moyen")}
          <div class="nom">${esc(u.nom)}</div>${traitsUnite(u)}</div>`).join("")}</div>
        <div class="niveau-traits">${e.traits.map(([t, n]) => {
          const vous = s && s.vous ? s.vous[t] : undefined;
          const cle = e.traits_cles && t in e.traits_cles;
          const manque = vous !== undefined && (vous || 0) < n;
          return `<span class="etiquette ${cle ? "cle" : ""} ${manque ? "manque" : ""}">${esc(t)} ${n}${vous !== undefined ? ` · vous ${vous || 0}` : ""}</span>`;
        }).join("")} ${verdict}</div>
      </div></div>`;
  }).join("")}</div>`;
}

/* Votre carry : étoiles (objectif selon le style) et objets clés (construits ou restés en composants). */
function carryHtml(v) {
  const e = v.etoiles, o = v.objets_carry;
  if (!e && !o) return "";
  return `<div class="section-titre"><h2>Votre carry</h2></div>
    <div class="comparaison" style="grid-template-columns:1fr 2fr">
      ${e ? `<div class="carte"><h4>Étoiles</h4>
        <div style="display:flex;gap:14px;align-items:center">${champ(e, "grand")}
          <div><b style="font-family:var(--titre);font-size:18px;color:var(--or-clair)">${esc(e.nom)} ${"★".repeat(e.etoiles)}</b>
            <div style="margin:4px 0">${e.etoiles >= e.cible ? `<span class="note vert"><b>✓</b>objectif ${e.cible}★ atteint</span>`
              : `<span class="note rouge"><b>✕</b>objectif ${e.cible}★ vers ${esc(e.quand)}</span>`}</div>
            <div class="discret petit">Copies vues en boutique : ${e.copies_vues} · achats repérés : ${e.achats}
              ${e.deux_etoiles_vers ? ` · 3 copies prises vers ${esc(e.deux_etoiles_vers)}` : ""}</div></div></div></div>` : ""}
      ${o ? `<div class="carte"><h4>Objets clés de ${esc(o.carry)} dans cette compo</h4>
        ${o.objets.map((x) => `<div class="recurrente">
          ${x.construit ? `<span class="note vert"><b>✓</b>construit</span>` : `<span class="note vide"><b>–</b>pas construit</span>`}
          <b style="color:var(--or-clair)">${esc(x.objet)}</b><span class="discret">= ${esc(x.recette.join(" + "))}</span>
          ${x.attente >= 3 ? `<span class="note orange"><b>!</b>recette sur le banc ${x.attente} rounds (${esc(x.de)} → ${esc(x.a)})</span>`
            : x.possible_des ? `<span class="discret petit">recette en main dès ${esc(x.possible_des)}</span>` : ""}</div>`).join("")}
        <p class="discret petit" style="margin:8px 0 0">« Construit » = présent sur votre plateau final (API Riot).</p></div>` : ""}
    </div>`;
}

/* Onglet « Revoir la partie » : curseur sur toutes les captures, repères des erreurs et des boutiques ratées. */
async function revoirHtml(a) {
  const caps = await app.api.captures(a.partie);
  if (!caps || !caps.length) return `<div class="vide-etat">Captures supprimées (parties de plus de 7 jours) : plus rien à revoir.</div>`;
  const index = {};
  caps.forEach((c, i) => { index[c.c] = i; });
  const reperes = [];
  a.constats.filter((c) => c.gravite > 0 && c.capture && c.capture in index)
    .forEach((c) => reperes.push({ i: index[c.capture], type: c.gravite === 2 ? "rouge" : "orange", texte: `${c.stage || ""} · ${c.titre}` }));
  ((a.vos_unites && a.vos_unites.reperes_boutique) || []).filter((b) => b.capture in index)
    .forEach((b) => reperes.push({ i: index[b.capture], type: "boutique", texte: `${b.stage || ""} · en boutique : ${b.unites.join(", ")}` }));
  app.revoir = { partie: a.partie, caps, reperes, i: 0 };
  return `
    <div class="revoir">
      <div class="revoir-image" id="revoir-image"><span class="discret">Chargement…</span></div>
      <div class="revoir-barre">
        <button class="btn-secondaire" onclick="app.revoirAller(app.revoir.i - 1)" title="Capture précédente (←)">‹</button>
        <div class="revoir-piste">
          <input type="range" id="revoir-curseur" min="0" max="${caps.length - 1}" value="0" oninput="app.revoirAller(+this.value)">
          <div class="revoir-reperes">${reperes.map((r) => `<i class="${r.type}" style="left:${(100 * r.i / Math.max(1, caps.length - 1)).toFixed(2)}%"
            title="${esc(r.texte)}" onclick="app.revoirAller(${r.i})"></i>`).join("")}</div>
        </div>
        <button class="btn-secondaire" onclick="app.revoirAller(app.revoir.i + 1)" title="Capture suivante (→)">›</button>
        <div class="revoir-info" id="revoir-info"></div>
      </div>
      <div class="revoir-legende"><span><i class="rouge"></i>erreur</span><span><i class="orange"></i>à améliorer</span>
        <span><i class="boutique"></i>unité clé dans la boutique</span><span class="discret">Flèches ← → du clavier pour avancer capture par capture.</span></div>
      <div class="revoir-liste">${reperes.sort((x, y) => x.i - y.i).map((r) => `<button class="repere-ligne" onclick="app.revoirAller(${r.i})">
        <i class="${r.type}"></i>${esc(r.texte)}</button>`).join("")}</div>
    </div>`;
}

/* Onglet « Vos unités » de l'analyse. */
function vosUnitesHtml(v, r) {
  if (!v) return `<div class="vide-etat">Pas de compo de référence trouvée pour cette partie (API indisponible, ou compo trop peu jouée dans les stats).</div>`;
  const i = app.fiches.length;
  app.fiches.push(v.fiche);
  const suivi = {};
  v.progression.forEach((p) => { suivi[p.niveau] = p; });
  const lus = v.progression.filter((p) => p.vous);
  const mesUnites = (r && r.unites) || [];
  return `
    <div class="carte ref-compo">
      <div><div class="surtitre">Compo de référence</div><h3>${esc(v.reference.nom)}</h3>
        <div>${badgeStyle(v.reference.style)} <span class="discret">place moyenne ${v.reference.place_moy ? v.reference.place_moy.toFixed(2) : "?"} chez les joueurs analysés</span></div></div>
      <button class="btn-secondaire" onclick="app.ouvrirFiche(${i})">Voir la fiche</button>
    </div>
    <div class="section-titre"><h2>Votre plateau final face à la compo</h2><span class="discret">d'après l'API Riot</span></div>
    <div class="comparaison">
      <div class="carte"><h4>Unités de la compo que vous aviez</h4>
        ${champsHtml(mesUnites.filter((u) => v.communs.includes(u.nom)), "moyen") || `<span class="discret">Aucune.</span>`}</div>
      <div class="carte"><h4>Unités clés qui manquaient</h4>
        ${v.manquants.length ? `<div class="champs">${v.manquants.map((u) => `<div class="niveau-unite">${champ(u, "moyen")}<div class="nom">${esc(u.nom)}</div>
          <small class="discret">${u.part} % des plateaux</small></div>`).join("")}</div>` : `<span class="note vert"><b>✓</b>aucune</span>`}</div>
      <div class="carte"><h4>Unités hors compo</h4>
        ${champsHtml(mesUnites.filter((u) => v.hors_compo.includes(u.nom)), "moyen") || `<span class="note vert"><b>✓</b>aucune</span>`}</div>
    </div>
    ${v.mon_carry && v.carry_ref ? `<div class="carte carry-compare">
      <div><span class="discret">Votre carry</span><b>${esc(v.mon_carry.nom)}</b><small>${esc(v.mon_carry.objets.join(", ") || "sans objet")}</small></div>
      <div class="fleche">vs</div>
      <div><span class="discret">Carry habituel</span><b>${esc(v.carry_ref.nom)}</b><small>${esc(v.carry_ref.objets.join(", ") || "—")}</small></div>
    </div>` : ""}
    ${carryHtml(v)}
    ${v.rolls && v.rolls.length ? `
    <div class="section-titre"><h2>Vos gros rolls</h2><span class="discret">rounds où vous avez dépensé de l'or sans monter de niveau</span></div>
    <table class="table"><thead><tr><th>Stage</th><th>Or dépensé</th><th>Niveau</th><th>Boutiques lues</th><th>Unités de la compo vues</th><th>Prises</th><th>Laissées</th></tr></thead><tbody>
      ${v.rolls.map((r) => `<tr><td><span class="etiquette stage">${esc(r.stage)}</span></td><td><b>${r.depense}</b> PO</td><td>${r.niveau}</td>
        <td class="discret">${r.boutiques}</td>
        <td>${Object.entries(r.vues).map(([n, k]) => esc(n) + (k > 1 ? " ×" + k : "")).join(", ") || `<span class="discret">aucune</span>`}</td>
        <td>${Object.keys(r.prises).map(esc).join(", ") || "—"}</td>
        <td>${r.laissees.length ? `<span class="note rouge"><b>✕</b>${esc(r.laissees.join(", "))}</span>` : `<span class="note vert"><b>✓</b>aucune</span>`}</td></tr>`).join("")}
    </tbody></table>` : ""}
    ${v.boutique ? `
    <div class="section-titre"><h2>Les unités de la compo dans votre boutique</h2>
      <span class="discret">${v.nb_boutiques} boutiques lues sur vos captures</span></div>
    <table class="table"><thead><tr><th>Unité</th><th>Dans la compo</th><th>Vue en boutique</th><th>Achats repérés</th><th>Stages</th><th>Plateau final</th></tr></thead><tbody>
      ${v.boutique.map((s) => {
        const finale = v.communs.includes(s.nom);
        const etat = finale ? `<span class="note vert"><b>✓</b>présente</span>`
          : s.vues >= 2 && !s.achats ? `<span class="note rouge"><b>✕</b>vue, jamais prise</span>`
          : s.vues ? `<span class="note orange"><b>!</b>absente</span>`
          : `<span class="note vide"><b>–</b>jamais sortie</span>`;
        return `<tr><td><div style="display:flex;align-items:center;gap:10px">${champ(s, "")}<span>${esc(s.nom)}${s.carry ? ` <span class="etiquette stage">Carry</span>` : ""}</span></div></td>
          <td class="discret">${s.part} % des plateaux</td><td><b>${s.vues}</b> fois</td><td>${s.achats}</td>
          <td class="discret">${esc(s.stages.join(", ") || "—")}</td><td>${etat}</td></tr>`;
      }).join("")}
    </tbody></table>
    <p class="discret petit" style="margin-top:10px">Une capture toutes les 4 secondes environ : pendant un gros roll, des boutiques passent entre deux captures,
      et un achat n'est repéré que si la case se vide sur une capture. Les chiffres sont donc des minimums.</p>` : ""}
    <div class="section-titre"><h2>Vos traits, niveau par niveau</h2>
      <span class="discret">${lus.length ? "« vous » = traits lus sur vos captures à la fin de chaque niveau" : "traits non lus sur les captures"}</span></div>
    ${niveauxHtml(v.fiche.niveaux, suivi)}
    <p class="discret petit" style="margin-top:12px">Traits en doré = traits clés de la compo à ce niveau. En orange = vous en aviez moins que visé.
      Lecture automatique du panneau des traits : une erreur de lecture reste possible.</p>`;
}

function champsHtml(unites, taille) {
  return unites && unites.length ? `<div class="champs">${unites.map((u) => champ(u, taille)).join("")}</div>` : "";
}

/* Profil : vos compos face à la méta. La fiche s'ouvre si la compo existe dans les stats. */
function tableMesCompos(liste, duo) {
  const meta = (app.compos && app.compos.donnees && app.compos.donnees.compos) || [];
  return `<table class="table"><thead><tr><th>Compo</th><th>Parties</th><th>${duo ? "Place d'équipe" : "Votre place"}</th>${duo ? "" : "<th>Méta</th>"}<th>${duo ? "Top 2" : "Top 4"}</th><th>Unités clés souvent absentes</th></tr></thead><tbody>
    ${liste.map((c) => {
      const fiche = meta.find((m) => m.nom === c.nom);
      let i = null;
      if (fiche) { i = app.fiches.length; app.fiches.push(fiche); }
      const ecart = c.meta ? c.place_moy - c.meta.place_moy : null;
      const verdict = ecart === null ? `<span class="discret">—</span>`
        : `${c.meta.place_moy.toFixed(2)} <span class="note ${ecart <= 0 ? "vert" : ecart <= 1 ? "orange" : "rouge"}" style="margin-left:6px">
            <b>${ecart <= 0 ? "✓" : "!"}</b>${ecart <= 0 ? "mieux que la méta" : "moins bien"}</span>`;
      return `<tr class="${fiche ? "cliquable" : ""}" ${fiche ? `onclick="app.ouvrirFiche(${i})"` : ""}>
        <td><div class="nom-compo" style="margin-bottom:10px">${esc(c.nom)} ${badgeStyle(c.style)}</div>${champsHtml(c.unites)}
          ${c.carrys.length ? `<div class="discret petit" style="margin-top:6px">Votre carry : ${esc(c.carrys.join(", "))}</div>` : ""}</td>
        <td>${c.n}</td><td><b>${c.place_moy.toFixed(2)}</b><div class="mini-places">${c.places.map((p) => placeHex(p, true)).join("")}</div></td>
        ${duo ? "" : `<td>${verdict}</td>`}
        <td><span class="barre-top4"><i style="width:${c.top4}%"></i></span>${c.top4} %</td>
        <td class="unites">${c.manquants.length ? esc(c.manquants.map((u) => `${u.nom} (${u.fois}×)`).join(", ")) : `<span class="discret">—</span>`}</td></tr>`;
    }).join("")}</tbody></table>`;
}

function tableCompos(liste, avecObjets) {
  const debut = app.fiches.length;
  app.fiches.push(...liste);
  const avecAug = liste.some((c) => c.augments && c.augments.top3 && c.augments.top3.length);
  const avecVic = liste.some((c) => c.victoires != null);
  return `<table class="table"><thead><tr><th>#</th><th>Style</th><th>Compo</th>${avecAug ? `<th title="Les plus adaptés à la compo d'après leur description (pas des statistiques)">Augments</th>` : ""}<th>Place moy.</th>${avecVic ? `<th title="Part des parties finies 1re">Victoire</th>` : ""}<th>Top 4</th><th>Plateaux</th>
    ${avecObjets ? "<th>Objets clés possibles</th>" : ""}</tr></thead><tbody>
    ${liste.map((c, i) => `<tr class="cliquable ${c.jouee ? "jouee" : ""}" onclick="app.ouvrirFiche(${debut + i})" title="Voir les unités de la compo">
      <td class="rang">${i + 1}</td><td>${badgeStyle(c.style)}</td>
      <td><div class="nom-compo" style="margin-bottom:${c.plateau && c.plateau.length ? 12 : 0}px">${esc(c.nom)}${c.jouee ? ` <span class="etiquette stage">votre compo</span>` : ""}${c.correspond ? ` <span class="etiquette stage">${c.correspond} de vos unités</span>` : ""}${c.avec_augment ? ` <span class="etiquette stage">va avec votre 1er augment</span>` : ""}</div>
        ${c.plateau && c.plateau.length ? champsHtml(c.plateau) : `<div class="unites">${esc((c.unites || []).join(", "))}</div>`}</td>
      ${avecAug ? `<td>${top3AugmentsHtml(c.augments)}</td>` : ""}
      <td>${c.place_moy.toFixed(2)}</td>
      ${avecVic ? `<td>${c.victoires != null ? c.victoires.toFixed(1).replace(".", ",") + " %" : "—"}</td>` : ""}
      <td><span class="barre-top4"><i style="width:${c.top4}%"></i></span>${Math.round(c.top4)} %</td>
      <td class="discret">${c.plateaux}</td>
      ${avecObjets ? `<td class="unites">${esc(c.construits.join(", ") || "—")}</td>` : ""}</tr>`).join("")}
    </tbody></table>`;
}

/* Graphique en ligne avec survol (réticule + bulle). Une seule mesure par graphique ; serie2 = repère en pointillé. */
function graphe(el, rounds, o) {
  const W = 400, H = 170, g = 30, d = 8, h = 10, b = 24;
  const n = rounds.length;
  const legende = o.serie2
    ? `<span><i style="border-color:${o.couleur}"></i>${o.legende1}</span><span><i style="border-color:#8a95a8;border-top-style:dashed"></i>${esc(o.serie2Texte)}</span>`
    : o.ref ? `<span><i style="border-color:#8a95a8;border-top-style:dashed"></i>${o.refTexte}</span>` : "";
  if (n < 2) { el.innerHTML = `<h3>${o.titre}</h3><p class="discret">Pas assez de données.</p>`; return; }
  const x = (i) => g + (i * (W - g - d)) / (n - 1);
  const y = (v) => H - b - ((v - o.min) * (H - b - h)) / (o.max - o.min);
  const chemin = (vals, escalier) => {
    let p = "", ouvert = false;
    vals.forEach((v, i) => {
      if (v == null) { ouvert = false; return; }
      if (!ouvert) { p += `M${x(i)},${y(v)}`; ouvert = true; }
      else if (escalier) p += `H${x(i)}V${y(v)}`;
      else p += `L${x(i)},${y(v)}`;
    });
    return p;
  };
  const vals = rounds.map((r) => r[o.cle]);
  const graduations = [o.min, Math.round((o.min + o.max) / 2), o.max];
  const etiquettesX = rounds.map((r, i) => (i === 0 || r.stage.split("-")[0] !== rounds[i - 1].stage.split("-")[0])
    ? `<text class="axe-txt" x="${x(i)}" y="${H - 6}" text-anchor="middle">${r.stage}</text>` : "").join("");
  el.innerHTML = `<h3>${o.titre}</h3><div class="legende">${legende}</div>
    <svg viewBox="0 0 ${W} ${H}" style="height:auto">
      ${graduations.map((v) => `<line class="grille" x1="${g}" x2="${W - d}" y1="${y(v)}" y2="${y(v)}"/><text class="axe-txt" x="${g - 6}" y="${y(v) + 3}" text-anchor="end">${v}</text>`).join("")}
      ${etiquettesX}
      ${o.ref != null ? `<line x1="${g}" x2="${W - d}" y1="${y(o.ref)}" y2="${y(o.ref)}" stroke="#8a95a8" stroke-width="1.5" stroke-dasharray="4 4"/>` : ""}
      ${o.serie2 ? `<path d="${chemin(o.serie2, true)}" fill="none" stroke="#8a95a8" stroke-width="2" stroke-dasharray="5 4"/>` : ""}
      <path d="${chemin(vals, o.escalier)}" fill="none" stroke="${o.couleur}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="reticule" x1="0" x2="0" y1="${h}" y2="${H - b}" stroke="#c8aa6e" stroke-width="1" visibility="hidden"/>
      <circle class="point" r="4.5" fill="${o.couleur}" stroke="#0a1428" stroke-width="2" visibility="hidden"/>
      <rect x="${g}" y="0" width="${W - g - d}" height="${H - b}" fill="transparent"/>
    </svg>`;
  const svg = el.querySelector("svg"), ret = svg.querySelector(".reticule"), pt = svg.querySelector(".point");
  let bulle = document.querySelector(".bulle");
  if (!bulle) { bulle = document.createElement("div"); bulle.className = "bulle cache"; document.body.appendChild(bulle); }
  svg.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect();
    const vx = ((ev.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.round(((vx - g) * (n - 1)) / (W - g - d))));
    const v = vals[i];
    ret.setAttribute("x1", x(i)); ret.setAttribute("x2", x(i)); ret.setAttribute("visibility", "visible");
    if (v != null) { pt.setAttribute("cx", x(i)); pt.setAttribute("cy", y(v)); pt.setAttribute("visibility", "visible"); }
    else pt.setAttribute("visibility", "hidden");
    bulle.innerHTML = `<b>${rounds[i].stage}</b> · ${o.titre} : ${v == null ? "non lu" : v + (o.unite ? " " + o.unite : "")}` +
      (o.serie2 && o.serie2[i] != null ? ` · repère ${o.serie2[i]}` : "") +
      (o.cle === "or" && rounds[i].depense >= 20 ? ` · dépensé ~${rounds[i].depense} PO` : "");
    bulle.classList.remove("cache");
    bulle.style.left = ev.clientX + 14 + "px"; bulle.style.top = ev.clientY - 34 + "px";
  });
  svg.addEventListener("mouseleave", () => { ret.setAttribute("visibility", "hidden"); pt.setAttribute("visibility", "hidden"); bulle.classList.add("cache"); });
}

window.addEventListener("pywebviewready", () => app.demarrer());
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { $("#loupe").classList.add("cache"); app.fermerFiche(); } });


/* Analyse : le 1er augment (3 proposés, celui choisi ; un clic corrige la lecture). */
function premierAugmentHtml(a) {
  const d = a.premier_augment;
  if (!d) return "";
  const choisi = d.choisi_par_vous != null ? d.choisi_par_vous : (d.sur ? d.choisi : null);
  const devine = choisi == null ? d.choisi : null;
  const ret = d.retenu;
  return `<div class="section-titre"><h2>Votre 1er augment</h2><span class="discret">${choisi != null
      ? "pris en compte pour les compos conseillées · cliquez sur un autre s'il y a une erreur"
      : "lecture pas sûre : cliquez sur celui que vous avez pris"}</span></div>
    <div id="premier-augment" class="augments-proposes">${d.proposes.map((x, i) => `
      <button class="augment-propose ${i === choisi ? "choisi" : ""} ${i === devine ? "devine" : ""}" onclick="app.choisirAugment(${i})" title="${esc(x.description || "")}">
        ${x.image ? `<img src="augments/${encodeURIComponent(x.image)}" alt="" onerror="this.style.visibility='hidden'">` : `<span class="augment-vide"></span>`}
        <span><b>${esc(x.nom)}</b>${x.traits && x.traits.length ? `<small>${esc(x.traits.join(", "))}</small>` : ""}
        ${i === choisi ? `<small class="pris">✓ choisi</small>` : i === devine ? `<small>probable ?</small>` : ""}</span></button>`).join("")}</div>
    ${ret && ret.traits && ret.traits.length ? `<p class="discret petit" style="margin-top:8px">Augment de trait (${esc(ret.traits.join(", "))}) : les compos de ce trait remontent dans les compos conseillées.</p>` : ""}`;
}

/* Analyse d'une partie Double Up : classement des équipes, votre plateau et celui du partenaire. */
function duoHtml(duo) {
  if (!duo) return "";
  const p = duo.partenaire;
  const plateau = (j) => `<div class="plateau-joueur">${(j.unites || []).map((u) => `<div class="unite-joueur">${champ(u, "moyen")}<div>${esc(u.nom)}</div></div>`).join("")}</div>`;
  return `<div class="section-titre"><h2>Votre duo</h2><span class="discret">équipe ${duo.equipe_place}e sur ${duo.nb_equipes}</span></div>
    ${p ? `<div class="carte duo-partenaire">
      <div class="duo-tete"><div><div class="surtitre">Partenaire</div><h3 style="margin:2px 0">${esc(p.nom)} <span class="discret">${p.placement}e · niveau ${p.niveau}</span></h3>
        <div class="discret">${esc(p.traits.slice(0, 2).join(" · "))}${p.carry ? " — carry " + esc(p.carry) : ""}</div></div>
        <div class="duo-chiffres">${duo.moi.degats || p.degats ? `<div><b>${duo.moi.degats}</b><span>vos dégâts aux joueurs</span></div><div><b>${p.degats}</b><span>les siens</span></div>` : ""}
          <div><b>${duo.moi.valeur}</b><span>force de votre plateau</span></div><div><b>${p.valeur}</b><span>la sienne</span></div></div></div>
      ${plateau(p)}
      <div class="discret petit" style="margin-top:8px">Unités en commun : ${duo.communes.length ? esc(duo.communes.join(", ")) : "aucune"}</div></div>` : ""}
    <table class="table" style="margin-top:12px"><thead><tr><th>Équipe</th><th>Joueurs</th></tr></thead><tbody>
      ${duo.equipes.map((e) => `<tr class="${e.vous ? "jouee" : ""}"><td>${placeHex(e.place, true)}</td><td>${e.joueurs.map((j) =>
        `<div><b>${esc(j.nom)}</b> <span class="discret">niv. ${j.niveau} · ${esc(j.traits.slice(0, 2).join(" · "))}${j.carry ? " — " + esc(j.carry) : ""}</span></div>`).join("")}</td></tr>`).join("")}
    </tbody></table>`;
}


/* Liste des parties enregistrées (Historique), avec le type de partie. */
function partiesHtml(parties) {
  return parties.map((p) => `
      <div class="partie" onclick="app.ouvrirAnalyse('${p.nom}')">
        ${p.file === "Double Up" && p.equipe_place ? placeHex(p.equipe_place, true) : placeHex(p.placement, true)}
        <div><div>${esc(p.date)}</div><div class="discret petit">${p.duree_min ? p.duree_min + " min · " : ""}${p.captures} captures</div>
          ${p.file ? `<span class="etiquette file-${p.file === "Classée" ? "classee" : p.file === "Normale" ? "normale" : "duo"}">${esc(p.file)}</span>` : ""}</div>
        <div><div class="compo">${p.en_cours ? "Partie en cours d'enregistrement…" : p.analysee ? esc(compoTexte(p)) : "Pas encore analysée"}</div>
          ${p.unites && p.unites.length ? `<div style="margin:12px 0 6px">${champsHtml(p.unites)}</div>` : ""}
          <div class="axe-ligne">${p.axe ? "Axe de progrès : " + esc(p.axe) : p.analysee ? "" : "Cliquez pour lancer l'analyse"}</div></div>
        <div>${badgeStyle(p.style)}</div>
        <div class="points">${p.notes ? notesHtml(p.notes, false) : ""}</div>
      </div>`).join("");
}


/* Placement : plateau de 4 rangées x 7 cases, pour chaque niveau et le plateau final.
   Les unités se déplacent par glisser-déposer ; votre placement est enregistré pour la compo. */
function placementHtml(c, cle) {
  const etapes = (c.niveaux || []).filter((e) => e.placement && e.placement.length)
    .map((e) => ({ titre: "Niveau " + e.niveau, placement: e.placement, unites: e.unites, perso: !!e.placement_perso, objet: e }));
  if (c.placement && c.placement.length) etapes.push({ titre: "Plateau final", placement: c.placement, unites: c.plateau, perso: !!c.placement_perso, objet: c });
  if (!etapes.length) return "";
  const i = etapes.length - 1;
  (app.placements = app.placements || {})[cle] = { compo: c.nom, etapes, i };
  return `<div class="placement" data-placement="${cle}">
    <div class="barre-placement">
      <div class="filtres etapes-placement">${etapes.map((e, j) => `<button class="filtre ${j === i ? "actif" : ""}" onclick="app.voirPlacement('${cle}', ${j})">${esc(e.titre)}</button>`).join("")}</div>
      <button class="btn-secondaire" onclick="app.api.ouvrir_lien('blitz')" title="Ouvre la page des compos de Blitz.gg dans votre navigateur">Voir les placements sur Blitz.gg ↗</button>
    </div>
    <div class="placement-corps"><div id="placement-${cle}">${plateauHexHtml(cle)}</div>
      <div class="placement-legende">
        <p style="margin-top:0"><b style="color:var(--or-clair)">Glissez-déposez les unités</b> pour reproduire un placement
          (par exemple celui de Blitz.gg) : il est enregistré pour cette compo. Placez le <b>plateau final</b> :
          les niveaux précédents reprennent les mêmes cases pour les unités qu'ils ont en commun.</p>
        <div><i class="role-carry"></i>Carry</div>
        <div><i class="role-garde"></i>Garde du corps (au contact du carry)</div>
        <div><i class="role-soutien"></i>Unités à distance</div>
        <div><i class="role-tank"></i>Tanks</div>
        <div><i class="role-combattant"></i>Combattants et carrys au corps à corps</div>
        <p class="discret petit">Sans placement enregistré, tft-record en calcule un (l'API Riot ne donne pas les positions) :
          carry dans le coin, entouré par vos unités contre les assassins, tanks devant.</p></div></div></div>`;
}

function plateauHexHtml(cle) {
  const p = app.placements[cle], e = p.etapes[p.i];
  const par = {};
  e.placement.forEach((x) => { par[x.rangee + "," + x.colonne] = x; });
  const info = Object.fromEntries((e.unites || []).map((u) => [u.id, u]));
  let html = `<div class="plateau-hex"><div class="plateau-sens">▲ adversaire
    <span class="etat-placement">${e.perso ? `· votre placement <a onclick="app.reinitialiserPlacement('${cle}')">revenir au calcul</a>` : "· placement calculé"}</span></div>`;
  for (let r = 0; r < 4; r++) {
    html += `<div class="rangee-hex ${r % 2 ? "decalee" : ""}">`;
    for (let col = 0; col < 7; col++) {
      const x = par[r + "," + col];
      const u = x && { ...(info[x.id] || {}), id: x.id, nom: x.nom };
      html += `<div class="case-hex ${x ? "role-" + x.role : ""}" ondragover="event.preventDefault()" ondrop="app.deposer(event, '${cle}', ${r}, ${col})"
        title="${x ? esc(x.nom) : ""}">${u ? `<div class="unite-placee" draggable="true" ondragstart="app.glisser(event, '${x.id}')">${champ(u, "petit")}</div>` : ""}</div>`;
    }
    html += `</div>`;
  }
  return html + `</div>`;
}
