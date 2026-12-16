<script>
  // Onglet ouvert alors qu'omnipotent l'est déjà dans un autre : il n'affiche que ceci (rien n'est chargé), et
  // prend le relais tout seul si l'autre onglet se ferme. ``arrete`` : l'autre onglet s'est fermé, mais omnipotent
  // (ou la version d'essai) ne répond plus : rien à reprendre ; la page se recharge s'il revient.
  let { arrete = false } = $props();
  $effect(() => { document.title = arrete ? "omnipotent (arrêté)" : "omnipotent (déjà ouvert)"; });
</script>

<div class="arrete deja-ouvert">
  {#if arrete}
    <h1>omnipotent ne répond plus</h1>
    <p>L'autre onglet est fermé, mais omnipotent (ou la version d'essai) est arrêté : cet onglet ne peut pas prendre le
      relais.</p>
    <p class="discret">Relance omnipotent (raccourci du bureau) ou rouvre l'essai : cette page se recharge toute seule
      quand il répond de nouveau. Sinon, ferme-la.</p>
  {:else}
    <h1>omnipotent est déjà ouvert dans un autre onglet</h1>
    <p>Ferme celui-ci (la croix de l'onglet) et reviens à l'autre.</p>
    <p class="discret">Si tu fermes l'autre onglet à la place, celui-ci prend le relais tout seul.</p>
  {/if}
</div>
