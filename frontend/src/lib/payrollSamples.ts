// Fictitious demo data (no real employee) for the payroll helper screens.
export const SAMPLE_QUESTION = 'Pourquoi mon net a baissé ce mois-ci ?';

export const SAMPLE_BULLETIN_CURRENT = `BULLETIN DE PAIE - Octobre 2026
Salarié : Claire MARTIN - Matricule 1004 - Employée, coefficient 280
Salaire de base                       2 750,00 €
Absence maladie (6 jours non maintenus)  -550,00 €
Prime d'objectifs                              0,00 €
SALAIRE BRUT                          2 200,00 €
Cotisations salariales                 -495,00 €
Prélèvement à la source (taux 5,3 %)   -110,00 €
NET À PAYER                           1 595,00 €`;

export const SAMPLE_BULLETIN_PREVIOUS = `BULLETIN DE PAIE - Septembre 2026
Salarié : Claire MARTIN - Matricule 1004 - Employée, coefficient 280
Salaire de base                       2 750,00 €
Absence maladie                                0,00 €
Prime d'objectifs                            300,00 €
SALAIRE BRUT                          3 050,00 €
Cotisations salariales                 -686,00 €
Prélèvement à la source (taux 5,3 %)   -162,00 €
NET À PAYER                           2 202,00 €`;

export const SAMPLE_DSN = `Bilan d'anomalies DSN mensuelle - Octobre 2026 (exemple fictif)

1. S21.G00.30.001 - NIR du salarié Martin Claire non conforme : clé de contrôle invalide. Anomalie BLOQUANTE.
2. S21.G00.40.007 - Nature du contrat absente pour le salarié matricule 1012. Anomalie BLOQUANTE.
3. S21.G00.62.002 - Motif de rupture du contrat renseigné sans date de fin de contrat. Anomalie NON BLOQUANTE.
4. S21.G00.78.001 - Base de cotisation assujettie (prévoyance) incohérente avec la rémunération déclarée pour le salarié matricule 1015. Anomalie NON BLOQUANTE.`;
