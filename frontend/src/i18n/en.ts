/** Every sentence the patient reads, except signature texts (patient/signatureExplainers.ts) and foods (diet/catalog.ts). */
export const en = {
  nav: { home: "Today", results: "My results", food: "Food", reminders: "Reminders", profile: "Profile" },
  footer: "This app helps you understand your results and remember your routine. It does not diagnose, and it does not replace your doctor. Do not start, stop or change any medicine, supplement or diet without talking to your care team. In an emergency, call 108 or go to the nearest hospital.",
  forYou: "What this means for you",
  learnMore: "Learn more",
  noResults: { title: "Your care team hasn't shared results yet", body: "When they do, we will explain them here in plain words." },
  closerLook: { title: "Your sample needs a closer look", body: "Your sample needs a closer look by your care team before results can be explained here." },
  results: {
    title: "My results explained", sub: "Take your time. Each card explains one thing.",
    looked: { title: "What we looked at", body: (n: string) => `We read the genetic changes found in your tumour sample, ${n} small changes in total.`, you: "These are changes in the tumour cells only, not changes you were born with or can pass on.", more: (f: string) => `Your lab's file was in ${f} format, a standard list of somatic (tumour-only) mutations.` },
    patterns: { title: "Patterns in the changes", body: (k: number) => `Changes in DNA leave patterns, like fingerprints. Scientists have catalogued these fingerprints. Your tumour shows ${k} main pattern${k === 1 ? "" : "s"}.`, you: "The patterns give your doctor clues about how the changes happened.", more: "The catalogue is COSMIC Mutational Signatures, used by researchers around the world." },
    patternsUnsure: { title: "Patterns in the changes", body: "Changes in DNA can leave patterns, like fingerprints. Your sample did not have enough information to read them clearly.", you: "This is common. Your doctor can tell you if another test would help." },
    share: (p: number) => `about ${p}% of the changes`,
    lessCertain: "This pattern is less certain because the sample was small.",
    tree: { title: "Your tumour's family tree", body: (n: number) => n === 1 ? "Tumours grow from one starting group of cells, called the trunk. We found one main group in your sample." : `Tumours grow from one starting group of cells, called the trunk. Over time, small new groups can branch off. We found ${n} groups in your sample.`, you: "Your doctor uses this to plan and to watch how things change.", more: "Doctors call this clonal evolution. Each group of similar cells is a clone." },
    teams: { title: "Teams of genes that work together", body: (names: string) => `Genes work in teams, like workers on an assembly line. Some changes affect a whole team. In your sample, these teams were affected: ${names}.`, you: "Knowing the team helps your doctor see the bigger picture, not just one gene.", more: "These teams are called biological pathways." },
    research: { title: "Matched to medical research", yes: "Your results match published research about some treatments.", yesYou: "Your oncologist will talk with you about what this means for you.", no: "No treatment research matched these results.", noYou: "That is a normal result, and your doctor will guide next steps.", more: "Every match comes from a published study, and your doctor can open each one." },
    questions: { title: "Questions to ask my doctor", body: "It can help to bring a few questions to your next visit." },
    about: "About these results",
  },
  q: {
    repair: "What does the DNA repair pattern mean for my treatment?", earlier: "Does my earlier treatment change what comes next?", tree: "How will you watch for changes over time?",
    tests: "Do I need any extra tests?", food: "Is there any food or supplement I should avoid during my treatment?", research: "What does the matching research mean in my case?", next: "What are the next steps for me?",
  },
  home: {
    hello: (n: string) => { const h = new Date().getHours(); const g = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; return n ? `${g}, ${n}` : g; },
    next: "Next reminder", dueNow: "Due now", allDone: "Nothing due right now", allDoneBody: "You are all caught up.", noSchedule: "No reminders yet", noScheduleBody: "Your doctor can set up your medicines, or you can add a supplement you already take.",
    today: "Today", food: "Today's food idea", week: (a: number, b: number) => `You took ${a} of ${b} doses this week`, weekNone: "Your week will show here once doses start.",
    results: (n: number) => `We explained ${n} part${n === 1 ? "" : "s"} of your results in plain words.`, resultsLink: "Read my results",
  },
  actions: { taken: "Taken", snooze: "Snooze 15 min", skip: "Skip" },
  skipReasons: ["Felt sick", "Forgot", "Ran out", "Other"],
  food: {
    title: "My recovery foods", sub: "Everyday foods that support overall health and recovery, approved by your doctor.", pending: "Your doctor is reviewing food ideas for you.", pendingBody: "They will appear here once approved.", none: "No food ideas yet", noneBody: "Fill in your food preferences and we will send ideas to your doctor.", toProfile: "Set food preferences",
    sections: { anti_inflammatory: "Anti-inflammatory", antioxidant_rich: "Antioxidant-rich, from food", gentle: "Gentle on the stomach", protein: "Protein to rebuild strength" },
    approved: (d: string) => `Doctor approved on ${d}`, note: "From your doctor", askFirst: "Ask your care team before making a big change to what you eat.",
  },
  reminders: {
    title: "My medicines and supplements", today: "Today", list: "What you take", history: "Last 30 days", pending: "Waiting for your doctor", pendingNote: "Your doctor will check this. Some supplements can affect cancer treatment.", declined: "Your doctor has declined this one",
    add: "Add a supplement I already take", works: "Reminders work while NutriNex is open or installed on this device.", noPush: "Notifications are off. You will still see reminders inside the app.", noDoses: "No doses today.", why: "Why are you skipping? (optional)",
  },
  profile: { title: "My profile", sub: "Your answers shape the food ideas we send to your doctor.", saved: "Saved. New food ideas were sent to your doctor.", notify: "Reminders on this device", turnOn: "Turn on reminders", on: "Notifications are on", blocked: "Notifications are blocked. You can allow them in your browser settings.", unsupported: "This browser cannot show notifications. You will still see reminders inside the app." },
} as const;
