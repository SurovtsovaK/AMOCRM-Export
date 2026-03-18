import os
import sys
from datetime import datetime

def get_executable_dir():
    """Получает директорию исполняемого файла"""
    if getattr(sys, 'frozen', False):
        # Если это скомпилированный exe
        return os.path.dirname(sys.executable)
    else:
        # Если это обычный Python скрипт
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def get_output_filename(prefix: str) -> str:
    """Генерирует имя файла для выходных данных"""
    # Используем директорию рядом с exe
    output_dir = get_executable_dir()
    
    # Формируем имя файла
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.join(output_dir, f"{prefix}_{timestamp}.xlsx")
    
    return filename 