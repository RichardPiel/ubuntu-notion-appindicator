#!/usr/bin/env python3
import gi
gi.require_version('AppIndicator3', '0.1')
from gi.repository import AppIndicator3, Gtk, GLib
import requests
import signal
import threading
import webbrowser
import subprocess
import os
from dotenv import load_dotenv
import json

# Charge les variables d'environnement
load_dotenv()

# Configuration des bases de données
with open('databases.json') as f:
    DATABASES = json.load(f)

NOTION_API_TOKEN = os.getenv('NOTION_API_TOKEN')
NOTION_VERSION = os.getenv('NOTION_VERSION', '2022-06-28')

# Configuration du son personnalisé (optionnel)
CUSTOM_SOUND_FILE = './notification.mp3'  # Remplacez par le chemin de votre fichier WAV

# Configuration de l'intervalle de rafraîchissement (en secondes)
REFRESH_INTERVAL = int(os.getenv('REFRESH_INTERVAL', '600'))  # 10 minutes par défaut

class NotionIndicator:
    def __init__(self):
        self.indicator = AppIndicator3.Indicator.new(
            "notion-indicator",
            "task-due",  # Icône de tâche plus parlante
            AppIndicator3.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        
        # Stockage des résultats
        self.database_results = {}
        self.total_count = 0
        self.previous_results = {}  # Pour détecter les nouvelles tâches

        # Création du menu principal
        self.create_menu()

        # Démarre le check périodique
        GLib.timeout_add_seconds(REFRESH_INTERVAL, self.update)  # Utilise la variable configurable
        self.update()

    def create_menu(self):
        self.menu = Gtk.Menu()
        
        # Titre du menu
        title_item = Gtk.MenuItem(label="Notion - Tâches")
        title_item.set_sensitive(False)
        self.menu.append(title_item)
        
        # Séparateur
        separator = Gtk.SeparatorMenuItem()
        self.menu.append(separator)
        
        # Les éléments de menu seront ajoutés dynamiquement dans update_menu()
        
        # Séparateur final
        final_separator = Gtk.SeparatorMenuItem()
        self.menu.append(final_separator)
        
        # Bouton Quitter
        quit_item = Gtk.MenuItem(label="Quitter")
        quit_item.connect("activate", self.quit)
        self.menu.append(quit_item)
        
        self.menu.show_all()
        self.indicator.set_menu(self.menu)

    def play_notification_sound(self):
        """Joue le son de notification personnalisé MP3"""
        # Joue uniquement le son personnalisé s'il existe
        if os.path.exists(CUSTOM_SOUND_FILE):
            try:
                # Pour les fichiers MP3, utilise mpg123 ou ffplay
                if CUSTOM_SOUND_FILE.lower().endswith('.mp3'):
                    try:
                        # Essaie mpg123 d'abord
                        subprocess.run(['mpg123', '-q', CUSTOM_SOUND_FILE], 
                                     capture_output=True, timeout=3)
                        print(f"Son MP3 joué: {CUSTOM_SOUND_FILE}")
                        return
                    except (subprocess.TimeoutExpired, FileNotFoundError):
                        try:
                            # Fallback vers ffplay
                            subprocess.run(['ffplay', '-nodisp', '-autoexit', '-loglevel', 'quiet', CUSTOM_SOUND_FILE], 
                                         capture_output=True, timeout=3)
                            print(f"Son MP3 joué avec ffplay: {CUSTOM_SOUND_FILE}")
                            return
                        except (subprocess.TimeoutExpired, FileNotFoundError):
                            print(f"Erreur: Impossible de lire le fichier MP3 {CUSTOM_SOUND_FILE}")
                            print("Installez mpg123: sudo apt install mpg123")
                            print("Ou installez ffmpeg: sudo apt install ffmpeg")
                else:
                    # Pour les autres formats (WAV, OGG, etc.)
                    subprocess.run(['paplay', CUSTOM_SOUND_FILE], 
                                 capture_output=True, timeout=2)
                    print(f"Son joué: {CUSTOM_SOUND_FILE}")
                    return
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                print(f"Erreur lors de la lecture du son: {e}")
        else:
            print(f"Fichier son introuvable: {CUSTOM_SOUND_FILE}")

    def show_notification(self, new_tasks_count):
        """Affiche une notification visuelle"""
        try:
            subprocess.run([
                'notify-send', 
                'Nouvelles tâches Notion', 
                f'{new_tasks_count} nouvelle(s) tâche(s) détectée(s) !',
                '--icon=task-due',
                '--urgency=normal'
            ], capture_output=True)
        except FileNotFoundError:
            print(f"Notification: {new_tasks_count} nouvelle(s) tâche(s) détectée(s) !")

    def check_new_tasks(self, new_results):
        """Vérifie s'il y a de nouvelles tâches et notifie si nécessaire"""
        if not self.previous_results:  # Première exécution
            self.previous_results = new_results.copy()
            return
        
        total_new = 0
        for db_name, new_count in new_results.items():
            old_count = self.previous_results.get(db_name, 0)
            if new_count > old_count:
                new_tasks = new_count - old_count
                total_new += new_tasks
                print(f"Nouvelles tâches dans {db_name}: +{new_tasks}")
        
        if total_new > 0:
            print(f"Total nouvelles tâches: {total_new}")
            self.play_notification_sound()
            self.show_notification(total_new)
            # Change temporairement l'icône pour attirer l'attention (sans dépréciation)
            self.indicator.set_icon_full("task-due-symbolic", "Nouvelles tâches")
            GLib.timeout_add_seconds(3, self.reset_icon)  # Remet l'icône normale après 3s
        
        self.previous_results = new_results.copy()

    def reset_icon(self):
        """Remet l'icône normale"""
        self.indicator.set_icon_full("task-due", "Notion Tâches")
        return False  # Arrête le timer

    def update_menu(self):
        # Supprime tous les éléments de menu existants
        for child in self.menu.get_children():
            self.menu.remove(child)
        
        # Recrée le menu complet
        # Titre du menu
        title_item = Gtk.MenuItem(label="Notion - Tâches")
        title_item.set_sensitive(False)
        self.menu.append(title_item)
        
        # Séparateur
        separator = Gtk.SeparatorMenuItem()
        self.menu.append(separator)
        
        # Bouton Rafraîchir
        refresh_item = Gtk.MenuItem(label="Rafraîchir")
        refresh_item.connect("activate", self.force_refresh)
        self.menu.append(refresh_item)
        
        # Séparateur
        separator2 = Gtk.SeparatorMenuItem()
        self.menu.append(separator2)
        
        # Ajoute les résultats pour chaque base de données
        for db_config in DATABASES:
            db_name = db_config['name']
            count = self.database_results.get(db_name, 0)
            
            # Crée l'élément de menu pour cette base de données
            menu_item = Gtk.MenuItem(label=f"{db_name}: {count}")
            menu_item.connect("activate", self.open_database, db_config)
            self.menu.append(menu_item)
        
        # Séparateur final
        final_separator = Gtk.SeparatorMenuItem()
        self.menu.append(final_separator)
        
        # Bouton Quitter
        quit_item = Gtk.MenuItem(label="Quitter")
        quit_item.connect("activate", self.quit)
        self.menu.append(quit_item)
        
        self.menu.show_all()
        
    def force_refresh(self, _):
        """Force une mise à jour immédiate des données"""
        print("Forçage du rafraîchissement des données...")
        self.update()

    def open_database(self, widget, db_config):
        """Ouvre la base de données Notion dans le navigateur"""
        database_id = db_config['database_id']
        url = f"https://notion.so/{database_id.replace('-', '')}"
        webbrowser.open(url)

    def get_database_count(self, db_config):
        """Récupère le nombre d'éléments pour une base de données donnée"""
        url = f"https://api.notion.com/v1/databases/{db_config['database_id']}/query"
        headers = {
            "Authorization": f"Bearer {os.getenv('NOTION_API_TOKEN')}",
            "Notion-Version": os.getenv('NOTION_VERSION', '2022-06-28'),
            "Content-Type": "application/json"
        }
        
        body = {}
        if 'filter' in db_config:
            body["filter"] = db_config['filter']

        try:
            res = requests.post(url, headers=headers, json=body)
            res.raise_for_status()
            data = res.json()
            return len(data.get("results", []))
        except Exception as e:
            print(f"Erreur Notion API pour {db_config['name']}:", e)
            return 0

    def update(self):
        def do_update():
            total = 0
            new_results = {}
            
            # Récupère les compteurs pour chaque base de données
            for db_config in DATABASES:
                count = self.get_database_count(db_config)
                new_results[db_config['name']] = count
                total += count
            
            # Met à jour l'interface dans le thread principal
            GLib.idle_add(self.update_ui, total, new_results)
        
        threading.Thread(target=do_update).start()
        return True  # pour relancer le timer

    def update_ui(self, total, new_results):
        """Met à jour l'interface utilisateur avec les nouveaux résultats"""
        self.total_count = total
        self.database_results = new_results
        
        # Vérifie les nouvelles tâches
        self.check_new_tasks(new_results)
        
        # Met à jour le label de l'indicateur
        self.indicator.set_label(f"Tâches: {total}", "100")
        
        # Met à jour le menu
        self.update_menu()

    def quit(self, _):
        Gtk.main_quit()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    NotionIndicator()
    Gtk.main()
