import os
import sys
import importlib

def test_imports():
    print("Тестирование импортов...")
    
    # Добавляем текущую директорию в PYTHONPATH
    current_dir = os.getcwd()
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    
    modules_to_test = [
        'src.auth',
        'src.structure',
        'src.utils',
        'pandas',
        'numpy',
        'requests',
        'ratelimit'
    ]
    
    for module in modules_to_test:
        try:
            importlib.import_module(module)
            print(f"✓ {module} - импортирован успешно")
        except ImportError as e:
            print(f"✗ {module} - ошибка импорта: {str(e)}")
            
    print("\nПроверка путей:")
    print(f"Текущая директория: {current_dir}")
    print(f"PYTHONPATH: {sys.path}")

if __name__ == "__main__":
    test_imports()
