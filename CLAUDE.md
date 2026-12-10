# Regras do repositório StudioPublic (público)

- Este repositório é público e leva só código, testes de código e o que já foi entregue. Regras de negócio, de design e de UX, planos, backlog, decisões estratégicas, nomes não aprovados e documentação técnica detalhada ficam em studiolibre/StudioPrivate (privado), nunca aqui (nem em commit, CHANGELOG, README, comentário ou site). Mensagem de commit descreve a mudança técnica, nunca a ideia de produto.
- Antes de qualquer demanda, leia `../StudioPrivate/CLAUDE.md` (regras completas, inclusive o Design System) e `../StudioPrivate/guides/contexto_projeto.txt`. As skills do time ficam em `../StudioPrivate/.claude/skills/`; para usá-las aqui, crie o atalho `.claude` apontando para essa pasta (ele é ignorado pelo git).
- O módulo de interface (`studiolibre_design_system`) e os testes de design, de catálogo de comandos e de guias vivem no repositório privado; `studiolibre_design_system.py` deste repositório só o carrega. Testes privados: `../StudioPrivate/rodar_privado.sh`.
- Trabalhar em develop; `main` só avança com o sim explícito do usuário e só depois de terminada uma feature completa. A develop dos dois repositórios (StudioPublic e StudioPrivate) é atualizada junto quando a mudança toca os dois, e a `main` dos dois avança juntos, com o sim explícito (decisão do usuário em 08/12/2026).
- Rode `./rodar_testes.sh` (e `../StudioPrivate/rodar_privado.sh` se mexer em interface) antes de enviar.
- Segredos vêm do .env, nunca colados. Resposta final curta, em português, em texto corrido e listas numeradas simples, dizendo o que não foi testado.
- Toda mudança no app do iPhone vale também para o Android na mesma entrega (regras completas no repositório privado).
