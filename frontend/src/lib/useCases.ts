// Single source of truth for the use-case titles and subtitles (sidebar + home tiles).
export const USE_CASES = {
  sf: { title: 'Configurer SuccessFactors', subtitle: 'Paramétrage, dépannage et bonnes pratiques, guides SAP cités' },
  workshop: { title: 'Générer une présentation', subtitle: "Restitution d'atelier au template HR Path" },
  recette: { title: 'Générer un cahier de recette', subtitle: 'Scénarios de test à partir de la spécification' },
  controle: { title: 'Contrôler ma paie avant clôture', subtitle: 'Écarts entre le journal du mois et celui du mois précédent' },
  salarie: { title: 'Répondre à un salarié', subtitle: 'Analyse du bulletin et réponse prête à envoyer' },
  dsn: { title: 'Comprendre une anomalie DSN', subtitle: 'Explication, correction et caractère bloquant' },
  synthese: { title: 'Synthèse de clôture client', subtitle: 'Mail mensuel : effectif, mouvements, arrêts, actions' },
  boss: { title: 'Interroger le BOSS et les conventions', subtitle: "Règles de paie avec l'article cité" },
  outils: { title: 'Créer un outil de contrôle', subtitle: 'Page de contrôle générée, exécutée sur votre poste' },
  paie: { title: 'Traiter mes arrêts de travail', subtitle: "Lecture, contrôle et envoi en paie" },
} as const;

// Short labels for the sidebar only (tiles keep the full titles above); each must fit on one line.
export const NAV_LABELS = {
  sf: 'SuccessFactors',
  workshop: 'Présentation',
  recette: 'Cahier de recette',
  paie: 'Arrêts de travail',
  outils: 'Outils de contrôle',
  boss: 'Conventions et BOSS',
  controle: 'Contrôle de paie',
  dsn: 'Anomalies DSN',
  salarie: 'Questions salariés',
  synthese: 'Synthèse client',
} as const;
