#!/usr/bin/env python3
"""Confere o app Controls do iPhone sem compilar: alvo, token no Keychain, só API própria, cores, papéis e regras de interface.

    python3 tests/agent/teste_app_controls.py
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import re

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


APP = RAIZ / "iosapp"
C = APP / "Controls"
projeto = (APP / "project.yml").read_text(encoding="utf-8")
confere("o projeto tem o alvo Controls com o identificador do app", "  Controls:" in projeto and "io.studiolibre.controls" in projeto)
confere("o alvo é só iPhone", projeto.split("  Controls:")[1].split("  StudioCompartilhar:")[0].count('TARGETED_DEVICE_FAMILY: "1"') == 1)
for nome in ("ControlsApp.swift", "Api.swift", "Telas.swift", "TerminalView.swift", "Cofre.swift", "Cores.swift"):
    confere(f"existe {nome}", (C / nome).exists())
codigo = "\n".join(p.read_text(encoding="utf-8") for p in C.glob("*.swift"))
confere("não define cor por código (só Cor.*)", not re.search(r"UIColor\(|Color\(red|Color\(\.|Color\.(red|green|blue|gray)", codigo.replace('Color("', "")))
confere("o token fica no Keychain, não em UserDefaults", 'Cofre.gravar("token"' in codigo and "UserDefaults" not in codigo)
confere("o app só fala com o endereço do Controls", set(re.findall(r"https?://[^\s\"/]+", codigo)) == {"https://controls.studiolibre.io"}, str(set(re.findall(r"https?://[^\s\"/]+", codigo))))
confere("a entrada é pelo Cloudflare Access, sem senha digitada no login", "ASWebAuthenticationSession" in codigo and "SecureField" not in (C / "Telas.swift").read_text(encoding="utf-8") and "SecureField" not in (C / "Api.swift").read_text(encoding="utf-8"))
confere("as abas vêm do papel (o app não decide o que mostrar)", "conta.telas" in codigo)
confere("ligar e desligar pede confirmação", "confirmationDialog" in codigo and "Desligar" in codigo)
confere("sair pede confirmação", "Sair deste aparelho?" in codigo)
confere("o terminal não executa nada no aparelho (só chama o servidor)", "Process(" not in codigo and "/api/app/v1/" in codigo)
confere("limpar e reiniciar o terminal pedem confirmação", "Limpar as saídas?" in codigo and "Reiniciar o shell?" in codigo)
confere("o terminal tem Interromper, Limpar e campo de resposta ao programa", all(x in codigo for x in ("Interromper", "Limpar", "Resposta ao programa")))
confere("tem estado vazio, erro com nova tentativa e carregando", "Tentar de novo" in codigo and "Nenhuma mensagem de suporte" in codigo and "Carregando" in codigo)
confere("Ajuda na Conta, sem comando nem variável", 'NavigationLink("Ajuda")' in codigo and "STUDIO_" not in codigo)
confere("não há link Pular para o conteúdo nem Voltar ao início (app nativo)", "Pular para o conteúdo" not in codigo and "Voltar ao início" not in codigo)
confere("os botões Ligar e Desligar não repetem o nome do serviço no rótulo", 'Button(s.no_ar ? "Desligar" : "Ligar")' in codigo)
telas = (C / "Telas.swift").read_text(encoding="utf-8")
admin = (C / "Admin.swift").read_text(encoding="utf-8")
term = (C / "TerminalView.swift").read_text(encoding="utf-8")
confere("o menu Conta fica à esquerda e Notificações à direita", "navigationBarLeading" in telas and 'navigationBarTrailing) { NavigationLink("Notificações")' in telas)
menu = (C / "MenuConta.swift").read_text(encoding="utf-8")
confere("Conta na ordem: Perfil, Novidades, Ajustes (só o dono) e Ajuda", telas.index('NavigationLink("Perfil")') < telas.index('NavigationLink("Novidades")') < telas.index('NavigationLink("Ajustes")') < telas.index('NavigationLink("Ajuda")') and 'conta.acoes.contains("variaveis")' in telas)
confere("Perfil tem nome, sexo biológico, identidade de gênero e nascimento", all(x in menu for x in ("Nome pelo qual prefere ser chamado", "Sexo biológico", "Identidade de gênero", "Data de nascimento")))
confere("Notificações lista os avisos e reabre o destino", "conta/avisos" in menu and "destino.chave = a.destino" in menu)
confere("Ajuda tem perguntas frequentes e formulário de mensagem", "Perguntas frequentes" in menu and "conta/ajuda" in menu and "Enviar mensagem" in menu)
confere("nenhuma seção repete o título da tela (Conta, Terminal)", 'Section("Terminal")' not in term and 'Section("Conta")' not in telas)
confere("a saída do terminal é uma linha por item, com título de navegação por comando", "SaidaEmLinhas" in term and ".isHeader" in term and "split(separator" in term)
confere("usuários: criar, editar, remover com confirmação e aplicar no Cloudflare", all(x in admin for x in ("usuarios/salvar", "usuarios/remover", "Remover \\(convidado.email)?", "Aplicar no Cloudflare?")))
confere("variáveis, nuvem e manutenção existem, com confirmação nas ações que param ou removem", all(x in admin for x in ("VariaveisView", "NuvemView", "ManutencaoView", "Desligar a continuidade?", "Remover \\(nome)?")) and "perigosas" in admin)
confere("segredos ficam ocultos até pedir para mostrar", "SecureField" in admin and "Mostrar o valor" in admin)
confere("o suporte pode ser respondido pelo papel que tem a permissão", "suporte/responder" in telas and "podeResponder" in telas)
av = (C / "Avisos.swift").read_text(encoding="utf-8")
confere("notificações do Controls: permissão uma vez após o login, registro do aparelho no servidor e remoção ao sair", all(x in av for x in ("requestAuthorization", "registerForRemoteNotifications", '"aparelho"', "removerAparelho")) and "removerAparelho()" in (C / "Api.swift").read_text(encoding="utf-8"))
confere("o toque na notificação abre a aba do destino, se a pessoa tiver acesso", "DestinoAviso" in av and "conta.telas.contains" in telas and ".tag(t.chave)" in telas)
confere("o Controls tem o direito de notificação (aps-environment) no projeto", "Controls/Controls.entitlements" in (RAIZ / "iosapp" / "project.yml").read_text(encoding="utf-8"))
print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)
