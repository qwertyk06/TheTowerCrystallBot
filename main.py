import pyautogui
import datetime, time # тайми не выкидываем, так как нужен слип  # noqa: E401
import pygetwindow as gw
import cv2
import numpy as np
import keyboard #для взятие скриншота по нажатию клавиши
import win32gui, win32ui, win32con, win32api  # noqa: E401
import win32process #, psutil # временно для отладки кликов в фоне
from ctypes import windll
from PIL import Image
# для логов
from loguru import logger
import sys
import random
import easyocr # ставим через pip install easyocr, а также torch и torchvision, если не установлены, чтобы читать текст с картинок (OCR)  

def setup_logger():
    logger.remove()  # Удаляем все предыдущие обработчики
    # Логи в консоль (красиво, для разработки)
    # logger.add(sys.stderr, format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {message}", level="TRACE") было
    # logger.add(sys.stderr, level="TRACE")
    logger.add("Logs/logGems_{time:YYYY-MM-DD}.log", rotation="1 day", retention="14 days", filter=lambda record: record["level"].name == "TRACE", level="TRACE")
    logger.add("Logs/log_{time:YYYY-MM-DD}.log", rotation="1 day", retention="14 days", level="DEBUG")
    logger.level("SUBTRACE", no=1, color="<black><dim><italic>", icon="🧩")
    logger.add(sys.stderr, level="SUBTRACE", 
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <level>{level.icon} </level> <level>{message}</level>"
)

def CropAndPrepare(Main_Screenshot, SearchArea, NeedDebugScreenShots, SaveName, CurrentTimeStr):
    SearchScreenShot = Main_Screenshot.crop(SearchArea) 
    if NeedDebugScreenShots:
        SearchScreenShot.save(f"Logs\\{SaveName}_{CurrentTimeStr}.png")    
    Screenshot_work = np.array(SearchScreenShot)
    Screenshot_work = cv2.cvtColor(Screenshot_work, cv2.COLOR_RGB2BGR)
    return SearchScreenShot, Screenshot_work

@logger.catch
def MakeWindowScreenShot(window_title="BlueStacks App Player 1"):
    try:
        active_window = gw.getWindowsWithTitle(window_title)[0]
    except IndexError:
        # print(f"Окно с заголовком '{window_title}' не найдено.")
        logger.warning(f"Окно с заголовком '{window_title}' не найдено.")
        exit()
    active_windowXY = (active_window.left, active_window.top)
    # x = active_window.left
    # y = active_window.top
    widthOfWindow = active_window.width
    heightOfWindow = active_window.height
    window_region = (active_windowXY[0], active_windowXY[1], widthOfWindow, heightOfWindow)
    try:
        active_window.activate()
    except Exception as e:
        # print(f"Не удалось активировать окно: {e}")
        return e, (0,0)
    WindowScreenshot = pyautogui.screenshot(region=window_region)
    return WindowScreenshot, active_windowXY

# переписано на объект для экономии ресурсов, к удалению
@logger.catch
def capture_inactive_window(window_title="BlueStacks App Player 1"):
    # 1. Находим хендл окна (HWND) по заголовку
    hwnd = win32gui.FindWindow(None, window_title)
    if not hwnd:
        logger.warning("При взятии скриншота неактивного окна, оно не найдено")
        return

    # 2. Получаем размеры окна
    left, top, right, bot = win32gui.GetWindowRect(hwnd)
    w = right - left
    h = bot - top

    # 3. Создаем контексты устройств (DC)
    hwndDC = win32gui.GetWindowDC(hwnd)
    mfcDC  = win32ui.CreateDCFromHandle(hwndDC)
    saveDC = mfcDC.CreateCompatibleDC()

    # 4. Создаем битмап
    saveBitMap = win32ui.CreateBitmap()
    saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
    saveDC.SelectObject(saveBitMap)

    # 5. Копируем содержимое окна (WM_PRINT)
    # Используем PrintWindow для перекрытых окон
    windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 3)
    # print(result)

    # 6. Преобразуем битмап в изображение PIL
    bmpinfo = saveBitMap.GetInfo()
    bmpstr = saveBitMap.GetBitmapBits(True)

    im = Image.frombuffer(
        'RGB',
        (bmpinfo['bmWidth'], bmpinfo['bmHeight']),
        bmpstr, 'raw', 'BGRX', 0, 1)

    # 7. Освобождаем ресурсы
    win32gui.DeleteObject(saveBitMap.GetHandle())
    saveDC.DeleteDC()
    mfcDC.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwndDC)

    return im

# сделаю захват скриншота через класс, чтобы секономить ресурсы, но при этом вызывать всё 1 строкой и при этом не падать при изменении окна
class WindowCapturer:
    def __init__(self, window_title="BlueStacks App Player 1"):
        self.window_title = window_title
        self.hwnd = win32gui.FindWindow(None, window_title)
        if not self.hwnd:
            raise Exception(f"Окно '{window_title}' не найдено")   
        self._init_resources()

    def _init_resources(self):
        """Вспомогательный метод для создания/обновления буферов"""
        left, top, right, bot = win32gui.GetWindowRect(self.hwnd)
        self.w = right - left
        self.h = bot - top

        # Инициализируем контексты
        self.hwndDC = win32gui.GetWindowDC(self.hwnd)
        self.mfcDC = win32ui.CreateDCFromHandle(self.hwndDC)
        self.saveDC = self.mfcDC.CreateCompatibleDC()

        # Создаем битмап под текущий размер
        self.saveBitMap = win32ui.CreateBitmap()
        self.saveBitMap.CreateCompatibleBitmap(self.mfcDC, self.w, self.h)
        self.saveDC.SelectObject(self.saveBitMap)

    def is_window_obscured(self):
        # if not target_hwnd or not win32gui.IsWindowVisible(target_hwnd):
        #     return "Скрыто или не существует"

        # 1. Получаем координаты нашего окна
        t_left, t_top, t_right, t_bottom = win32gui.GetWindowRect(self.hwnd)
        
        # 2. Идем по окнам, которые находятся ВЫШЕ нашего в Z-порядке
        hwnd = win32gui.GetWindow(self.hwnd, win32con.GW_HWNDPREV)
        
        while hwnd:
            if win32gui.IsWindowVisible(hwnd):
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                
                # Проверяем пересечение прямоугольников
                # Если хотя бы часть нашего окна НЕ перекрыта этим окном, идем дальше
                if not (left >= t_right or right <= t_left or top >= t_bottom or bottom <= t_top):
                    return False
                    # Если окно-перекрыватель полностью закрывает наше:
                    # if left <= t_left and right >= t_right and top <= t_top and bottom >= t_bottom:
                    #     # return f"Полностью перекрыто окном: {win32gui.GetWindowText(hwnd)}"
                    #     return False
                    # Если просто пересекаются (можно усложнить для расчета % площади)
                    # return "Частично перекрыто" 
            
            hwnd = win32gui.GetWindow(hwnd, win32con.GW_HWNDPREV)

        return True

    def _update_if_resized(self):
        """Проверяет, изменился ли размер окна, и пересоздает буферы"""
        left, top, right, bot = win32gui.GetWindowRect(self.hwnd)
        current_w = right - left
        current_h = bot - top

        if current_w != self.w or current_h != self.h:
            # print(f"Размер изменился на {current_w}x{current_h}, обновляем ресурсы...")
            self.cleanup() # Удаляем старые мелкие ресурсы
            self._init_resources() # Создаем новые под новый размер

    def get_screenshot(self):
        # 1. Проверяем размер перед каждым снимком
        self._update_if_resized()

        # 2. Делаем захват
        # Флаг 3 (PW_RENDERFULLCONTENT) важен для захвата в фоне
        windll.user32.PrintWindow(self.hwnd, self.saveDC.GetSafeHdc(), 3)

        # 3. Конвертируем
        bmpinfo = self.saveBitMap.GetInfo()
        bmpstr = self.saveBitMap.GetBitmapBits(True)

        return Image.frombuffer(
            'RGB',
            (bmpinfo['bmWidth'], bmpinfo['bmHeight']),
            bmpstr, 'raw', 'BGRX', 0, 1
        )

    def cleanup(self):
        """Освобождение системных ресурсов"""
        try:
            self.saveDC.DeleteDC()
            self.mfcDC.DeleteDC()
            win32gui.ReleaseDC(self.hwnd, self.hwndDC)
            win32gui.DeleteObject(self.saveBitMap.GetHandle())
        except Exception:
            pass # На случай, если ресурсы уже удалены

@logger.catch
def СutoffScreenShot(Screenshot):
    left, top, right, bottom = BetterСutoffBorders
    CroppedScreenshot = Screenshot.crop((left, top, right, bottom))
    return CroppedScreenshot

@logger.catch
def SavePictures(Screenshot_base, Screenshot, CurrentTimeStr, top_left, bottom_right, FoundName, val):
    # первая картинка, а второе это массив!
    Screenshot_base.save(f"Logs\\region_screen_{CurrentTimeStr}.png")
    # Отрисуйте рамку вокруг найденного изображения
    cv2.rectangle(Screenshot, top_left, bottom_right, (0, 255, 255), 2)
    # Сохраните скриншот с выделенным изображением
    cv2.imwrite(f'Logs\\{CurrentTimeStr} {FoundName}{val*100:.2f}.png', Screenshot)

@logger.catch
def TryToFindImageSQDIFF(template, Screenshot):
# есть ложные срабатывания на уровне истинных, походу не подходит (с учетом изменения масштаба что уже есть) и нет истинных срабатываний //не юзать
    result = cv2.matchTemplate(Screenshot, template, cv2.TM_SQDIFF_NORMED)

    # Найдите максимальное значение совпадения и его координаты
    min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

    # Координаты верхнего левого угла найденного изображения
    # cv2.minMaxLoc возвращает максимальное значение в max_val
    # max_loc возвращает координаты, соответствующие этому значению
    top_left = max_loc
    # Вычислите координаты нижнего правого угла
    templateH, templateW = template.shape[:-1]
    bottom_right = (top_left[0] + templateW, top_left[1] + templateH)

    return min_val, max_val, top_left, bottom_right

@logger.catch
def TryToFindImageCCORR(template, Screenshot):
    # TM_CCORR_NORMED ложныеположительные результаты походу очень близки к истинным результатам (порог ложного срабатывания 0,82) (порог истинного срабатывания начинаетс с порога ложного срабатывания и идет до 0,9373... причем оно срабатывает и на повернутое кратное 90... но на уровне ложного(видимо из-за того что искомое квадрат), а вот полное совпадение (без поворота) наверное 0,845)
    result = cv2.matchTemplate(Screenshot, template, cv2.TM_CCORR_NORMED)

    # Найдите максимальное значение совпадения и его координаты
    min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

    # Координаты верхнего левого угла найденного изображения
    # cv2.minMaxLoc возвращает максимальное значение в max_val
    # max_loc возвращает координаты, соответствующие этому значению
    top_left = max_loc
    # Вычислите координаты нижнего правого угла
    templateH, templateW = template.shape[:-1]
    bottom_right = (top_left[0] + templateW, top_left[1] + templateH)

    return min_val, max_val, top_left, bottom_right

@logger.catch
def TryToFindImageCCOEFF(template, Screenshot):
    # TM_CCOEFF_NORMED истинное срабатывание где-то от 0.5, есть ошибки на мало где то 0,365
    result = cv2.matchTemplate(Screenshot, template, cv2.TM_CCOEFF_NORMED)

    # Найдите максимальное значение совпадения и его координаты
    min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

    # Координаты верхнего левого угла найденного изображения
    # cv2.minMaxLoc возвращает максимальное значение в max_val
    # max_loc возвращает координаты, соответствующие этому значению
    top_left = max_loc
    # Вычислите координаты нижнего правого угла
    templateH, templateW = template.shape[:-1]
    bottom_right = (top_left[0] + templateW, top_left[1] + templateH)

    return min_val, max_val, top_left, bottom_right

def background_click(parent_hwnd, x, y):

    # сперва жмем на основное окно
    def JustClick(h,param):
        # win32gui.PostMessage(h, win32con.WM_MOUSEMOVE, l2param, lparam)
        # попытка имитировать движение мыши, чтобы активировать окно
        # пока пробуем ложно активировать текушее окно, потом для вспомогательных попробуем активировать главное
        # 1. Говорим ГЛАВНОМУ окну, что оно теперь активно (но не поднимаем его)
        win32gui.PostMessage(parent_hwnd, win32con.WM_ACTIVATE, win32con.WA_ACTIVE, 0)
        # 2. Тупо клик оп ВЛОЖЕННОМУ окну
        win32gui.PostMessage(h, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, param) #нажатие
        time.sleep(ClickTimer.GiveClickTime()) 
        win32gui.PostMessage(h, win32con.WM_LBUTTONUP, 0, param) #отпускание
        # 3. Говорим ГЛАВНОМУ окну, что оно снова неактивно
        # time.sleep(0.05)
        # win32gui.PostMessage(parent_hwnd, win32con.WM_ACTIVATE, win32con.WA_INACTIVE, 0)
        # time.sleep(0.05)
        # win32gui.PostMessage(h, win32con.WM_CANCELMODE, 0, 0)
        # win32gui.PostMessage(h, win32con.WM_CAPTURECHANGED, 0, 0)
# ещё один вариант, сохранил на будущее, чтобы не потерять
# import os
# def adb_click(x, y):
#     # BlueStacks обычно висит на порту 5555 или 5554 (можно глянуть в настройках)
#     os.system(f"adb shell input tap {x} {y}")
# Включи в настройках BlueStacks "ADB". Там будет написан адрес (например, 127.0.0.1:5555).
# В коде (или консоли) сначала сделай:
# adb connect 127.0.0.1:5555

    # Чистый клик по главному окну не проканал
    # lparam = win32api.MAKELONG(x, y)
    # JustClick(parent_hwnd, lparam)

    # теперь ищем внутренние окна
    bordersPiccels = (1, 48) # left, top
    # исхожу из того что изображение это слой 437x776 в текщем размере окна
    def callback(hwnd, results):
        # Проверяем, какому PID принадлежит это окно
        _, found_pid = win32process.GetWindowThreadProcessId(hwnd)
        # if found_pid == pid: # and 
        if win32gui.IsWindowVisible(hwnd):
            rect = win32gui.GetClientRect(hwnd)
            w, h = rect[2], rect[3]
            if w > 0 and h > 0:
                cls = win32gui.GetClassName(hwnd)
                txt = win32gui.GetWindowText(hwnd)
                results.append((hwnd, cls, w, h, txt))
        return True
    windows = []
    win32gui.EnumChildWindows(parent_hwnd, callback, windows)
    
    # print(f"\n{'HWND':<10} | {'Class':<25} | {'Size':<10} | {'Title'}")
    # print("-" * 70)
    # Координаты упаковываются в один параметр (LPARAM) y — в старшее слово, x — в младшее
    lparam = win32api.MAKELONG(x- bordersPiccels[0], y - bordersPiccels[1])
    for h, c, w, h_sz, t in windows:
        # print(f"{h:<10} | {c:<25} | {w}x{h_sz:<5} | {t}")
        if t == "HD-Player":
            JustClick(h, lparam)
        # break

class GiveMeHumanTimeClick():
    def __init__(self, min_delay=0.037, max_delay=0.25):
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.sigma = (max_delay - min_delay) / 6  # 99.7% значений будет в этом диапазоне
        self.lastClickTime = time.time()

    def GiveClickTime(self):
        # по идее если последний клик был давно (минуты) то надо бы делать клик подлинее...
        delay = random.gauss((self.min_delay+self.min_delay)/2, self.sigma)
        pause = time.time() - self.lastClickTime
        # logger.log("SUBTRACE",f"последний клик был {pause:.2f} секунд назад")
        if pause > 311:
            delay = delay * 1.21
        elif pause > 0.1 and pause < 5:
            delay = delay * 0.87
        self.lastClickTime = time.time()
        if delay < self.min_delay*0.9:
            delay = random.uniform(self.min_delay, self.max_delay)
        if delay > self.max_delay*1.27:
            delay = random.uniform(self.min_delay, self.max_delay)
        # logger.log("SUBTRACE",f"Задержка перед кликом: {delay:.2f} секунд")
        return(delay)

def MegaClick(FindingCoord, ClickCoord, max_val, WorkingName, 
    GlobalContext, # Main_Screenshot, Screenshot, CurrentTimeStr, WindowVisible, active_windowXY, NeedDebugScreenShots   -- не буду менять, только юзать
    LocalContext, # FoundCounter, FoundTime, SomethingFound, СurrentPosX, СurrentPosY -- буду менять и возвращать
    ):
    """Процедура которая обрабатывает клик по найденному изображению, не зависимо от того о каком изображении идет речь, и от того активно окно или нет"""
    FoundCounter, FoundTime, SomethingFound, СurrentPosX, СurrentPosY = LocalContext
    Main_Screenshot, Screenshot, CurrentTimeStr, WindowVisible, active_windowXY, NeedDebugScreenShots = GlobalContext

    logger.trace (f"Изображение чётко найдено в координатах: {FindingCoord[0]} - {FindingCoord[1]}, достоверность= {max_val*100:.2f}%")
    if NeedDebugScreenShots:
        FoundName = "Found"+WorkingName+"Banner"
        SavePictures(Main_Screenshot, Screenshot, CurrentTimeStr, FindingCoord[0], FindingCoord[1], FoundName, max_val)
    FoundCounter += 1
    x_pos_in_win, y_pos_in_win = ClickCoord
    if FoundCounter == 1:
        # запоминаем текущие координаты для хардового способа с активированием окна
        СurrentPosX, СurrentPosY = pyautogui.position()
    if FoundCounter >= 1 and not WindowVisible:
        # пока так по уродски, потом надо добавить выбор русской строки
        logger.trace (f"Тихий клик по {WorkingName}-ному баннеру по координатам {x_pos_in_win+active_windowXY[0]}, {y_pos_in_win+active_windowXY[1]}")
        background_click(active_window._hWnd, x_pos_in_win, y_pos_in_win)
        time.sleep(0.1) # небольшой слип, а то походу на один и тот же баннер приходится по нескольку кливов, из-за того что он не успевает исчезать, а мы его снова находим
        FoundTime = datetime.datetime.now()
    if FoundCounter >= 7:
        # пора врубать хардовый способ
        SomethingFound = True
    if FoundCounter >= 1 and WindowVisible:
        x_pos = active_windowXY[0] + x_pos_in_win
        y_pos = active_windowXY[1] + y_pos_in_win
        pyautogui.moveTo(x_pos, y_pos)
        if pyautogui.position() == (x_pos, y_pos):
            logger.trace (f"Клик из-за {WorkingName} по координатам {x_pos}, {y_pos}")
            pyautogui.click()
            pyautogui.moveTo(СurrentPosX, СurrentPosY)
            SomethingFound = False
            FoundCounter = 0
            FoundTime = datetime.datetime.now()
            time.sleep(0.1)
    
    return FoundCounter, FoundTime, SomethingFound, СurrentPosX, СurrentPosY

def MediumClick (ClickCoord, WindowVisible, active_windowXY):

    x_pos_in_win, y_pos_in_win = ClickCoord
    logger.log ("SUBTRACE", f"Медиум клик по координатам {x_pos_in_win}, {y_pos_in_win}.")
    
    СurrentPosX, СurrentPosY = pyautogui.position()
    if not WindowVisible:
        # пока так по уродски, потом надо добавить выбор русской строки
        # logger.trace (f"Тихий клик по {WorkingName}-ному баннеру по координатам {x_pos_in_win+active_windowXY[0]}, {y_pos_in_win+active_windowXY[1]}")
        background_click(active_window._hWnd, x_pos_in_win, y_pos_in_win)
        time.sleep(0.1) # небольшой слип, а то походу на один и тот же баннер приходится по нескольку кливов, из-за того что он не успевает исчезать, а мы его снова находим
        # FoundTime = datetime.datetime.now()
    # if FoundCounter >= 7:
    #     # пора врубать хардовый способ
    #     SomethingFound = True
    if WindowVisible:
        x_pos = active_windowXY[0] + x_pos_in_win
        y_pos = active_windowXY[1] + y_pos_in_win
        pyautogui.moveTo(x_pos, y_pos)
        if pyautogui.position() == (x_pos, y_pos):
            # logger.trace (f"Клик из-за {WorkingName} по координатам {x_pos}, {y_pos}")
            pyautogui.click()
            pyautogui.moveTo(СurrentPosX, СurrentPosY)
            # SomethingFound = False
            # FoundCounter = 0
            # FoundTime = datetime.datetime.now()
            time.sleep(0.1)
    
    # return FoundCounter, FoundTime, SomethingFound, СurrentPosX, СurrentPosY

def check_mode():
    """
    Проверяет аргументы командной строки на наличие ключа.
    Если ключ передан и он верный — возвращает True (Рабочий режим).
    В любых других случаях — False (Режим дебага).
    """
    # sys.argv — это список всех аргументов, переданных при запуске.
    # Первый элемент sys.argv[0] — это всегда имя самого файла.
    if len(sys.argv) > 1:
        provided_key = sys.argv[1] # Берем первый аргумент после имени файла
        if provided_key == PRODUCTION_KEY:
            return True # НЕ дебаг, включаем рабочий режим
            
    return False # Ключа нет или он неверный — включаем дебаг

def text_to_number(result, Type):
    # 1 Волна, 2 будут деньги (они же цены)
    if not result:                    
        logger.log("SUBTRACE","Ошибка: распознание ничего не вернуло.")
        return None
    if isinstance(result, str):
        # print("Это строка!")    
        text_str = result
    else:
        text_str = result[0][1]

    # 1. Очищаем строку
    if Type == 1:
        text_wave = text_str[:5]  # отрезаем слово "Волна" или "Wave"
        if not (text_wave == 'Волна' or text_wave == 'Wave '):
            logger.log("SUBTRACE",f"Ошибка: строка '{text_str}' не попадает в ожидаемый формат.")
            return None
        text_wave = text_str[5:]
        Multiplier = 1
    elif Type == 2:
        text_buks = text_str[:1]
        if not (text_buks == '$' or text_buks == '5' or text_buks == 's'):
            logger.log("SUBTRACE",f"Ошибка: строка '{text_str}' не попадает в ожидаемый формат.")
            return None
        text_str = text_str[1:]  # отрезаем слово "$"

    if Type == 2 or Type == 3:
        text_Mult = text_str[-1:]  # букву множителя если есть
        if (text_Mult == 'K' or text_Mult == 'К' or text_Mult == 'k' or text_Mult == 'к'):
            Multiplier = 1000
            text_wave = text_str[:-1]
        elif (text_Mult == 'M' or text_Mult == 'М' or text_Mult == 'm' or text_Mult == 'м'):
            Multiplier = 1000000
            text_wave = text_str[:-1]                    
        elif (text_Mult == 'B' or text_Mult == 'В' or text_Mult == 'b' or text_Mult == 'в'):
            Multiplier = 1000000000
            text_wave = text_str[:-1]
        else:
            Multiplier = 1
            text_wave = text_str


    # Заменяем возможные запятые на точки (для корректных float чисел)
    cleaned = text_wave.replace(',', '.').strip()
    # Удаляем все пробелы внутри строки (например, "1 250" -> "1250")
    cleaned = cleaned.replace(' ', '')
    
    # 2. Пробуем сконвертировать
    try:
        # Если в строке есть точка, переводим в дробное число
        if '.' in cleaned:
            return int(float(cleaned)*Multiplier)
        # Если точки нет, переводим в целое число
        return int(cleaned)*Multiplier
    except ValueError:
        # Если в строке остались буквы или мусор, вернется None
        logger.log("SUBTRACE",f"Ошибка: строка '{cleaned}') не является ожидаемым форматом.")
        return None

##############################################################################################

setup_logger()
PRODUCTION_KEY = "work_mode"
IS_WORK = check_mode()

if IS_WORK:
    logger.info("=== [PRODUCTION MODE] ===")
else:
    logger.info("=== [DEBUG MODE] ===")

if not IS_WORK:
    # Инициализируем ридер с поддержкой русского и английского языков
    # Параметр gpu=True включает ускорение на видеокарте
    reader = easyocr.Reader(["en", "ru"], gpu=True)
    
active = True
BetterСutoffBorders = (103, 114, 103+200, 114+200)# left, top, right, bottom
# пока через глобальную переменную, потом посмотрим //это координаты внутренного круга... проблема осложнена тем активны ли нижние панели прокачки или нет
# width, height = 473, 801 # размеры центрального круга в текущем окне, переделать на автоматическое определение размеров круга в окне -- оно мне вообще надо??
SecondCutoffBorder = (73 , 15, 73+57, 15+41) # на эти координаты я буду резать для поиска на уже повернутом скрине
SearchAdArea = (4, 285, 114, 750)
# (9, 355) на (109, 690) - макс и мин координаты найденных баннеров, всё поле 490 на 832 предположительно
SearchMenuAdArea = (2, 122, 100, 180) # область поиска баннера в меню
# Скриншот его в LookingImages\LookingImage2.png, там он в левом верхнем углу
SearchFinalArea = (15, 505, 15+400, 505+150) # область поиска финального баннера
SearchButtonBattleArea = (88, 569, 88+282, 569+174) # область поиска кнопки "Бой" на экране
SearchFinalADArea = (6, 215, 6+446, 215+442) # область баннера финальной рекламы 

# Загрузим скриншот рекламного баннера
template = cv2.imread('LookingImages\\LookingImage1.png')
template1H, template1W = template.shape[:-1] # высота и ширина шаблона
template1_work = np.array(template)
template1_work = cv2.cvtColor(template1_work, cv2.COLOR_RGB2BGR)
threshold_1_1=0.77 # четкое совпадение, можно кликать

# Загрузим скриншот летающей по кругу хуёвиники
template = cv2.imread('LookingImages\\LookingImage3.png')
template3H, template3W = template.shape[:-1] # высота и ширина шаблона
template3_work = np.array(template)
template3_work = cv2.cvtColor(template3_work, cv2.COLOR_RGB2BGR)
threshold_3_1=0.83 # четкое совпадение, можно кликать

# Загрузим скриншот окончания раунда (частичный)
template = cv2.imread('LookingImages\\LookingImage4.png')
template4H, template4W = template.shape[:-1] # высота и ширина шаблона
template4 = np.array(template)
template4 = cv2.cvtColor(template4, cv2.COLOR_RGB2BGR)
threshold_4_1=0.77 # четкое совпадение, можно кликать

# Загрузим скриншот клавиши начала забега
template = cv2.imread('LookingImages\\LookingImage5.png')
template5H, template5W = template.shape[:-1] # высота и ширина шаблона
template5 = np.array(template)
template5 = cv2.cvtColor(template5, cv2.COLOR_RGB2BGR)
threshold_5_1=0.77

# Загрузим скриншот крестика закрытия рекламы
template = cv2.imread('LookingImages\\LookingImage6.png')
template6H, template6W = template.shape[:-1] # высота и ширина шаблона
template6 = np.array(template)
template6 = cv2.cvtColor(template6, cv2.COLOR_RGB2BGR)
threshold_6_1=0.75 # четкое совпадение, можно кликать

window_title = "BlueStacks App Player 1" # заголовок окна, который нужно найти, чтобы брать скриншоты

# активируем окно в начале забега
active_window = gw.getWindowsWithTitle(window_title)[0]
WinMC = (1161, 0, 439, 754) #координаты окна игры, в переменной потому что применяются 3 раза в тексте
try:
    # Принудительная активация через Win32 API
    win32gui.ShowWindow(active_window._hWnd, 9)  # SW_RESTORE
    win32gui.MoveWindow(active_window._hWnd, WinMC[0], WinMC[1], WinMC[2], WinMC[3], True)
    win32gui.SetForegroundWindow(active_window._hWnd)
except Exception as e:
    # print(f"Не удалось установить окно на передний план: {e}")
    logger.debug(f"Не удалось установить окно на передний план: {e}")
    # exit()з


# активация объекта для взятия скриншотов
scanner = WindowCapturer(window_title)
WindowVisible = scanner.is_window_obscured()
ClickTimer = GiveMeHumanTimeClick()

# обнуление переенных
SomethingFound = False
FoundCounter = 0; FoundCounterAd = 0; FoundCounterBlock = 0  # noqa: E702
CurrentTime= datetime.datetime.now()
CurrentTimeStr = datetime.datetime.now().strftime("%Y %m %d%H-%M-%S %f")[:-3]# time.strftime("%Y%m%d-%H%M%S")
delta10s = datetime.timedelta(seconds=10)
delta30s = datetime.timedelta(seconds=30)
delta10m = datetime.timedelta(minutes=10)
delta30m = datetime.timedelta(minutes=30)
delta12m = datetime.timedelta(minutes=12)
LastWindowsActivateTime = datetime.datetime.now()
AcivateWindowCounter = 0
DetectingTime = datetime.datetime.now()
FoundBlockTime = datetime.datetime.now()
FoundAdTime = datetime.datetime.now()
FoundFinalTime = datetime.datetime.now()
RoundEnds = False
СurrentPosX, СurrentPosY = pyautogui.position()
# переменные для чтения текста с экрана
TimeWaveRead = datetime.datetime.now()
DelayBetweenWaveRead = datetime.timedelta(seconds=0)
# переменные для управления 
NextAdSearchTime = datetime.datetime.now() - datetime.timedelta(hours=2)
NextBlockSearchTime = datetime.datetime.now() - datetime.timedelta(hours=2)
NeedLookForFinal = True
NeedLookForButtonBattle = True
NeedLookForFinalAd = True

NeedDelaydDebugScreenShots = False

TimeDelayBetweenRounds = datetime.timedelta(minutes=random.randint(11, 19), seconds=random.randint(0, 59)) # рандомная задержка между раундами от 5 до 15 минут, чтобы не быть совсем уж как робот

logger.info(f"Программа запущена, в {CurrentTimeStr} время...")

while active:

    CurrentTime = datetime.datetime.now()
    CurrentTimeStr = datetime.datetime.now().strftime("%Y %m %d %H-%M-%S %f")[:-3] # time.strftime("%Y%m%d-%H%M%S")

    # маленькое управление программой, выйти 
    if keyboard.is_pressed('shift+F9'):
        if keyboard.is_pressed('ctrl+shift+F9'):
            try:
                # Ручная активация через Win32 API
                win32gui.ShowWindow(active_window._hWnd, 9)  # SW_RESTORE
                win32gui.MoveWindow(active_window._hWnd, WinMC[0], WinMC[1], WinMC[2], WinMC[3], True)
                # shell = win32com.client.Dispatch("WScript.Shell")
                # shell.SendKeys('%')
                pyautogui.press('alt') 
                win32gui.SetForegroundWindow(active_window._hWnd)
            except Exception as e:
                # print(f"Не удалось установить окно на передний план: {e}")
                logger.debug(f"Не удалось установить окно на передний план: {e}")
                # exit()
        else:
            active = False
            logger.info("Программа завершена по нажатию клавиш 'shift+F9'")
            continue

    #маленькое управление программой, отжим фокуса, если вручную поймал блок 2 кристалла 
    if keyboard.is_pressed('o'):
        if keyboard.is_pressed('shift+o'):
            if keyboard.is_pressed('ctrl+shift+o'):
                FoundAdTime = datetime.datetime.now()
                FoundBlockTime = datetime.datetime.now()
                logger.log("SUBTRACE", "Сброс времени поиска баннера и блока на текущее время")
            else:
                FoundAdTime = datetime.datetime.now()-datetime.timedelta(hours=2)
                FoundBlockTime = datetime.datetime.now()-datetime.timedelta(hours=2)
                logger.log("SUBTRACE", "Сброс времени поиска баннера и блока на принудительный поиск с этого момента")
    else:
        SomethingFound = False
        FoundCounter = 0; FoundCounterAd = 0; FoundCounterBlock = 0  # noqa: E702
        #маленькое управление программой, сделать скриншот по нажатию клавиши P

    # активируем окно, если что-то найдено
    if (SomethingFound and not WindowVisible) or (SomethingFound and FoundCounter >= 180):
        # если что-то найдено надо активировать окно, и нет смысла что-то делать до того как оно активируется
        if (CurrentTime - LastWindowsActivateTime > delta10s) or (FoundCounter >= 180): # пытаюсь активировать не чаще чем раз в 10 секунд 
            LastWindowsActivateTime = CurrentTime
            AcivateWindowCounter += 1

            CurrentActiveWindow_hwnd = win32gui.GetForegroundWindow()
            if CurrentActiveWindow_hwnd != active_window._hWnd:
                OldActiveWindow_hwnd = CurrentActiveWindow_hwnd
            try:
                active_window.activate()
                # active_windowXY = (active_window.left, active_window.top)
                # скорее всего это не нужно, ибо исколняется и ниже
            except Exception as e:
                logger.debug(f"Не удалось активировать окно: {e}")
                try:
                    # Принудительная активация через Win32 API
                    win32gui.ShowWindow(active_window._hWnd, 9)  # SW_RESTORE
                    win32gui.MoveWindow(active_window._hWnd, WinMC[0],WinMC[1],WinMC[2],WinMC[3], True)
                    # shell = win32com.client.Dispatch("WScript.Shell")
                    # shell.SendKeys('%')
                    pyautogui.press('alt') 
                    win32gui.SetForegroundWindow(active_window._hWnd)
                except Exception as e:
                    # print(f"Не удалось установить окно на передний план: {e}")
                    logger.debug(f"Не удалось установить окно на передний план: {e}")
                    # exit()
                else:
                    AcivateWindowCounter = 0
                    LastWindowsActivateTime = CurrentTime + delta10s
            else:
                AcivateWindowCounter = 0
                LastWindowsActivateTime = CurrentTime + delta10s

    # определяем активно окно или нет
    WindowVisible = scanner.is_window_obscured()

    try:
        active_windowXY = (active_window.left, active_window.top)	
    except IndexError:
        logger.warning(f"Окно с заголовком '{window_title}' не найдено.")
        exit()

    # принудительны разворот окна перед скриншотом (разворот без активации)
    if win32gui.IsIconic(active_window._hWnd):
        win32gui.ShowWindow(active_window._hWnd, 4)  # SW_SHOWNOACTIVATE
    try:
        Main_Screenshot = scanner.get_screenshot()
    except Exception as e:
        logger.warning(f"Ошибка при получении скриншота: {e}")
        exit()

    if Main_Screenshot is None:
        logger.warning(f"Не удалось сделать скриншот окна '{window_title}'.")   
        # видимо окно закрылось в процессе, завершаем программу
        exit()	  

    # часть управления здесь потому что для него нужне скриншот
    if keyboard.is_pressed('F8'):
        CurrentTimeStr = datetime.datetime.now().strftime("%Y %m %d %H-%M-%S %f")[:-3]
        Main_Screenshot.save(f"Logs\\Screenshot_{CurrentTimeStr}.png")
        logger.info("Скриншоты будут сохранены по нажатию клавиши F8")
        NeedDebugScreenShots = True
        if keyboard.is_pressed('shift+F8'):
            NeedDebugRotatedScreenShots = True
    else:
        NeedDebugScreenShots = False
        NeedDebugRotatedScreenShots = False
    Screenshot = СutoffScreenShot(Main_Screenshot)

# Справка по методам сравнения шаблонов в OpenCV:
# cv2.TM_SQDIFF / TM_SQDIFF_NORMED: Вычисляют квадратичную разность. Лучшее совпадение — это тоже максимум (не смотря на то что ИИ-шка пиздит обратное). 
# cv2.TM_CCORR / TM_CCORR_NORMED: Вычисляют корреляцию. Лучшее совпадение — это максимум.
# cv2.TM_CCOEFF / TM_CCOEFF_NORMED: Вычисляют коэффициент корреляции (учитывают среднюю яркость). Лучшее совпадение — это максимум. 
# похоже нормализация работает очень нормально и все результаты для нее чем больше тем лучше и от 0 до 1.

    # здесь будет поиск летающей по кругу хуёвиники, с учётом поворота
    Screenshot = Main_Screenshot.crop(BetterСutoffBorders)
    # NeedDebugScreenShots = False
    if NeedDebugScreenShots:
        Screenshot.save(f"Logs\\Cutted_screen_{CurrentTimeStr}.png")
    Scr_width, Scr_height = Screenshot.size
    Screenshot = np.array(Screenshot)
    AngleStep = 7
    with logger.catch(f"Ошибка при поиске с поворотом"):  # noqa: F541
        for angle in range(0, 360, AngleStep):
            # Повернуть изображение на заданный угол
            M = cv2.getRotationMatrix2D((Scr_width // 2, Scr_height // 2), -angle, 1)
            rotated_Screenshot = cv2.warpAffine(Screenshot, M, (Scr_width, Scr_height))
            if NeedDebugRotatedScreenShots:
                cv2.imwrite(f'Logs\\result{CurrentTimeStr} rot {angle}.png', rotated_Screenshot)
            # Ищем шаблон на скриншоте
            rotated_gropped_Screenshot = Image.fromarray(rotated_Screenshot)
            rotated_gropped_Screenshot = rotated_gropped_Screenshot.crop(SecondCutoffBorder)
            rotated_gropped_Screenshot = np.array(rotated_gropped_Screenshot)
            min_val, max_val, top_left, bottom_right = TryToFindImageCCORR(template3_work,rotated_gropped_Screenshot)

            if NeedDebugRotatedScreenShots:
                cv2.imwrite(f'Logs\\result{CurrentTimeStr} {max_val:.2f} rot {angle}.png', rotated_gropped_Screenshot)   

            if max_val >= threshold_3_1:
                top_left = (top_left[0] + SecondCutoffBorder[0], top_left[1] + SecondCutoffBorder[1])
                bottom_right = (bottom_right[0] + SecondCutoffBorder[0], bottom_right[1] + SecondCutoffBorder[1])
                M_inv = cv2.invertAffineTransform(M)
                points = np.array([top_left, bottom_right])
                original_points = cv2.transform(points.reshape(-1, 1, 2), M_inv)
                original_points = original_points.squeeze()
                top_left_fin = (int(original_points[0][0]), int(original_points[0][1]))
                bot_right_fin = (int(original_points[1][0]), int(original_points[1][1]))

                logger.trace (f"Изображение чётко найдено при повороте на {angle} градусов в координатах: {top_left_fin} - {bot_right_fin}, достоверность= {max_val*100:.2f}%")
                DetectingTime = datetime.datetime.now()
                FoundCounterBlock += 1
                if FoundCounterBlock >=1:   
                    if FoundCounterAd == 1:
                        # запоминаем текущие координаты для хардового способа с активированием окна
                        СurrentPosX, СurrentPosY = pyautogui.position()
                    x_pos_in_win = (top_left_fin[0] + bot_right_fin[0])//2 + BetterСutoffBorders[0]
                    y_pos_in_win = (top_left_fin[1] + bot_right_fin[1])//2 + BetterСutoffBorders[1]
                    background_click(active_window._hWnd, x_pos_in_win, y_pos_in_win)
                    logger.trace (f"Тихий клик по блоку по координатам {x_pos_in_win+active_windowXY[0]}, {y_pos_in_win+active_windowXY[1]} при повороте на {angle} градусов")
                    FoundBlockTime = datetime.datetime.now()
                if FoundCounterBlock >= 7:
                    # пора врубать хардовый способ
                    SomethingFound = True
                if WindowVisible and FoundCounterBlock >= 7:
                    x_pos = active_windowXY[0] + x_pos_in_win
                    y_pos = active_windowXY[1] + y_pos_in_win
                    pyautogui.moveTo(x_pos, y_pos)
                    if pyautogui.position() != (x_pos, y_pos):
                        continue # скипаем клики если мышь ещё в пути
                    logger.trace (f"Клик по блоку по координатам {x_pos}, {y_pos} при повороте на {angle} градусов")
                    pyautogui.click()
                    pyautogui.moveTo(СurrentPosX, СurrentPosY)
                    SomethingFound = False
                    FoundCounterBlock = 0
                    FoundBlockTime = datetime.datetime.now()
                break
            else:
                if datetime.datetime.now() - DetectingTime > delta10s:
                    DetectingTime = datetime.datetime.now()
                    FoundCounterBlock = FoundCounterBlock-1 if FoundCounterBlock > 0 else 0 # если баннер не найден, то уменьшаем счетчик, но не меньше 0

    # теперь ищу рекламные баннеры, чтобы кликать по ним
    SearchAreaScreenShot = Main_Screenshot.crop(SearchAdArea) # отрежу с запасом  
    if NeedDebugScreenShots:
        SearchAreaScreenShot.save(f"Logs\\Cutted_AdScreen_{CurrentTimeStr}.png")
    if CurrentTime >= NextAdSearchTime:
        Screenshot_work = np.array(SearchAreaScreenShot)
        Screenshot_work = cv2.cvtColor(Screenshot_work, cv2.COLOR_RGB2BGR)
        with logger.catch(message=f"Ошибка при поиске рекламного баннера"):  # noqa: F541
            min_val, max_val, top_left, bottom_right = TryToFindImageCCOEFF(template1_work, Screenshot_work)
            if max_val >= threshold_1_1:
                # print(f"Изображение чётко найдено в координатах: {top_left} - {bottom_right}, достоверность= {max_val*100:.2f}%")
                logger.trace (f"Изображение чётко найдено в координатах: {top_left} - {bottom_right}, достоверность= {max_val*100:.2f}%")
                if NeedDebugScreenShots:
                    # Screenshot.save(f"Logs\\AdBanner_{CurrentTimeStr}.png")
                    FoundName = "FoundAdBanner"
                    SavePictures(Main_Screenshot, Screenshot, CurrentTimeStr, top_left, bottom_right, FoundName, max_val)

                # сперва пробуем тихий клик, пока появояется окно и двигается мышь ничего у нас не проиходит, если оно успеет нажаться то ок, если нет, само собой развернётся окно и всё пойдет по старому сценарию

                FoundCounterAd += 1
                x_pos_in_win = top_left[0] + template1W//2 + SearchAdArea[0]
                y_pos_in_win = top_left[1] + template1H//2 + SearchAdArea[1]
                if FoundCounterAd == 1:
                    # запоминаем текущие координаты для хардового способа с активированием окна
                    СurrentPosX, СurrentPosY = pyautogui.position()
                if FoundCounterAd >= 1 and not WindowVisible:
                    logger.trace (f"Тихий клик по рекламному баннеру по координатам {x_pos_in_win+active_windowXY[0]}, {y_pos_in_win+active_windowXY[1]}")
                    background_click(active_window._hWnd, x_pos_in_win, y_pos_in_win)
                    time.sleep(0.1) # небольшой слип, а то походу на один и тот же баннер приходится по нескольку кливов, из-за того что он не успевает исчезать, а мы его снова находим
                    FoundAdTime = datetime.datetime.now()
                if FoundCounterAd >= 7:
                    # пора врубать хардовый способ
                    SomethingFound = True
                if FoundCounterAd >= 1 and WindowVisible:
                    x_pos = active_windowXY[0] + top_left[0] + template1W//2 + SearchAdArea[0]
                    y_pos = active_windowXY[1] + top_left[1] + template1H//2 + SearchAdArea[1]
                    pyautogui.moveTo(x_pos, y_pos)
                    if pyautogui.position() != (x_pos, y_pos):
                        continue # скипаем клики если мышь ещё в пути
                    logger.trace (f"Клик по рекламному баннеру по координатам {x_pos}, {y_pos}")
                    pyautogui.click()
                    pyautogui.moveTo(СurrentPosX, СurrentPosY)
                    SomethingFound = False
                    FoundCounterAd = 0
                    FoundAdTime = datetime.datetime.now()    
            else:
                FoundCounterAd = FoundCounterAd-1 if FoundCounterAd > 0 else 0 # если баннер не найден, то уменьшаем счетчик, но не меньше 0
    
    FoundCounter = max(FoundCounterAd, FoundCounterBlock)

    # проверка окончания раунда  
    if CurrentTime - max(FoundAdTime, FoundBlockTime) > TimeDelayBetweenRounds:
        # если давно не было найдено ничего, то предполагаем что матч закончился и надо его закончить и запустить новый
        # проводим поиск закрывающего баннера чтобы не сомневаться 
    
        SearchFinalScreenShot = Main_Screenshot.crop(SearchFinalArea) 
        if NeedDebugScreenShots:
            SearchFinalScreenShot.save(f"Logs\\Cutted_FinalScreen_{CurrentTimeStr}.png")
        Screenshot_work = np.array(SearchFinalScreenShot)
        Screenshot_work = cv2.cvtColor(Screenshot_work, cv2.COLOR_RGB2BGR)
        with logger.catch(message=f"Ошибка при финального баннера"):  # noqa: F541
            min_val, max_val, top_left, bottom_right = TryToFindImageCCOEFF(template4, Screenshot_work)
            if max_val >= threshold_4_1:
                x_pos_in_win = top_left[0] + template4W//2 + SearchFinalArea[0] + 105
                y_pos_in_win = top_left[1] + template4H//2 + SearchFinalArea[1] 
                # time.sleep(1.3+random.uniform(0.1, 2.3)) 
                res = MegaClick((top_left, bottom_right), (x_pos_in_win, y_pos_in_win), max_val, "FinalBanner",
                    (Main_Screenshot, Screenshot, CurrentTimeStr, WindowVisible, active_windowXY, NeedDebugScreenShots),
                    (FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY)
                )
                FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY = res
                time.sleep(1.9+random.uniform(0.1, 2.33)) 
                RoundEnds = True
                TimeDelayBetweenRounds = datetime.timedelta(minutes=random.randint(11, 19), seconds=random.randint(0, 59)) # обновляем рандомость зарежки
                # FoundFinalTime = datetime.datetime.now() #делается в мегаклике
            # else:
            #     if RoundEnds and FoundFinalTime + delta30s < CurrentTime:
            #         # если матч закончился, то дадим себе 30 секунд на поиск нового рекламного баннера и запуск нового матча
            #         RoundEnds = False
    # RoundEnds = True

    # иногда, изредка появляется реклама после игры... попробуем ее автоматически закрывать
    if (RoundEnds and ((CurrentTime - FoundFinalTime) > datetime.timedelta(seconds=5))) or ((CurrentTime - max(FoundAdTime, FoundBlockTime)) > datetime.timedelta(minutes=21)):
        SearchButtonFinaAdlScreenShot = Main_Screenshot.crop(SearchFinalADArea) 
        if NeedDebugScreenShots:
            SearchButtonFinaAdlScreenShot.save(f"Logs\\Cutted_SearchButtonFinaAdlScreenShot_{CurrentTimeStr}.png")
        Screenshot_work = np.array(SearchButtonFinaAdlScreenShot)
        Screenshot_work = cv2.cvtColor(Screenshot_work, cv2.COLOR_RGB2BGR)
        with logger.catch(message=f"Ошибка при поиске клавиши закрытия финальной рекламы"):  # noqa: F541
            min_val, max_val, top_left, bottom_right = TryToFindImageCCOEFF(template6, Screenshot_work)
            if max_val >= threshold_6_1:
                x_pos_in_win = top_left[0] + template6W//2 + SearchFinalADArea[0]
                y_pos_in_win = top_left[1] + template6H//2 + SearchFinalADArea[1] 
                # time.sleep(1.3+random.uniform(0.1, 2.3)) 
                res = MegaClick((top_left, bottom_right), (x_pos_in_win, y_pos_in_win), max_val, "FinalADArea",
                    (Main_Screenshot, Screenshot, CurrentTimeStr, WindowVisible, active_windowXY, NeedDebugScreenShots),
                    (FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY)
                )
                FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY = res
                time.sleep(1.9+random.uniform(0.1, 2.33)) 
                RoundEnds = True

    
    if (RoundEnds and ((CurrentTime - FoundFinalTime) > datetime.timedelta(minutes=5))) or ((CurrentTime - max(FoundAdTime, FoundBlockTime)) > datetime.timedelta(minutes=22)):
        # 2. Запускаем новый матч
        Screenshot, Screenshot_work = CropAndPrepare(Main_Screenshot, SearchButtonBattleArea, NeedDebugScreenShots, "StarNewRun_ScreenShot", CurrentTimeStr)
        with logger.catch(message=f"Ошибка при старте забега"):  # noqa: F541
            min_val, max_val, top_left, bottom_right = TryToFindImageCCOEFF(template5, Screenshot_work)
            if max_val >= threshold_5_1:
                x_pos_in_win = top_left[0] + template5W//2 + SearchButtonBattleArea[0]
                y_pos_in_win = top_left[1] + template5H//2 + SearchButtonBattleArea[1] 
                # time.sleep(0.5) 
                res = MegaClick((top_left, bottom_right), (x_pos_in_win, y_pos_in_win), max_val, "StartButton",
                    (Main_Screenshot, Screenshot, CurrentTimeStr, WindowVisible, active_windowXY, NeedDebugScreenShots),
                    (FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY)
                )
                time.sleep(0.7) 
                FoundCounter, FoundFinalTime, SomethingFound, СurrentPosX, СurrentPosY = res
                RoundEnds = False
            else:
                FoundFinalTime = datetime.datetime.now()
                # pass
    else:
        pass
        # 1. ищем рекламный баннер в меню

    if not IS_WORK:
        # для начала научимся читать номер волны
        if NeedDebugScreenShots:
            NeedDelayedDebugScreenShots = True

        if (CurrentTime - TimeWaveRead) > DelayBetweenWaveRead:
            Screenshot_work = Main_Screenshot.crop([213, 421, 213+120, 421+18]) # область чтения номера волны
            # Screenshot_work2 = Main_Screenshot.crop([10, 42, 10+137, 42+32]) # область чтения денег со значком $ (который сбоит) и множителем K, M, B
            Screenshot_work2 = Main_Screenshot.crop([25, 42, 25+79, 42+28]) # область чтения денег БЕЗ значка $ (который сбоит) и множителем K, M, B
            Screenshot_work3 = Main_Screenshot.crop([305, 597, 305+81, 597+26]) # область первой цены со значком $ и множителем K, M, B
            Screenshot_work4 = Main_Screenshot.crop([111, 676, 111+81, 676+26]) # область чтения второй цены со значком $ и множителем K, M, B

            if NeedDebugScreenShots or NeedDelaydDebugScreenShots:
                Screenshot_work.save(f"Logs\\WaveNumber_Screenshot_{CurrentTimeStr}.png")
                Screenshot_work2.save(f"Logs\\Money_Screenshot_{CurrentTimeStr}.png")
                Screenshot_work3.save(f"Logs\\Price1_Screenshot_{CurrentTimeStr}.png")
                Screenshot_work4.save(f"Logs\\Price2_Screenshot_{CurrentTimeStr}.png")
                NeedDelaydDebugScreenShots = False
            # 1. Конвертируем PIL Image в массив NumPy (формат RGB)    
            img_array = np.array(Screenshot_work)
            # 2. Переводим из RGB в BGR (стандарт для OpenCV)
            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
            result = reader.readtext(img_bgr)

            img_array = np.array(Screenshot_work2)
            # 2. Переводим из RGB в BGR (стандарт для OpenCV)
            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
            result2 = reader.readtext(img_bgr, allowlist='0123456789,.$MBK', width_ths=0.7,
            low_text=0.35, # По умолчанию 0.4. Снижаем, чтобы склеить букву
            decoder='beamsearch')

            def PrepareAndUse (Screenshot_work):
                img_array = np.array(Screenshot_work)
                img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                scale_factor = 5
                target_width = int(img_bgr.shape[1] * scale_factor)
                target_height = int(img_bgr.shape[0] * scale_factor)
                img_large = cv2.resize(img_bgr, (target_width, target_height), interpolation=cv2.INTER_CUBIC)

                # 3. Переводим в оттенки серого
                gray = cv2.cvtColor(img_large, cv2.COLOR_BGR2GRAY)

                # 4. ИНВЕРСИЯ И БИНАРИЗАЦИЯ (Критический шаг)
                # С помощью cv2.THRESH_BINARY_INV мы убиваем синий фон (делаем его белым),
                # а белый текст превращаем в строгий и четкий ЧЕРНЫЙ цвет.
                # _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                _, thresh = cv2.threshold(gray, 140, 255, cv2.THRESH_BINARY_INV)

                # # --- ДВЕ НОВЫЕ СТРОКИ ПРОТИВ ПОТЕРИ ТЕКСТА ПОСЛЕ ЗАПЯТОЙ ---
                # # Создаем горизонтальный прямоугольник (высота 1, ширина 7 пикселей)
                # # Он склеит невидимым мостиком микро-запятую с цифрами слева и справа
                # kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 1))
                # thresh_connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)


                # 5. Добавляем БЕЛЫЕ поля вокруг получившегося черного текста
                # Теперь, когда текст черный, value=255 создаст правильный белый "воздух"
                img_final = cv2.copyMakeBorder(
                    thresh, 30, 30, 30, 30, 
                    borderType=cv2.BORDER_CONSTANT, 
                    value=255
                )

                # 6. Распознавание со стандартными (стабильными) параметрами
                result = reader.readtext(
                    img_final, 
                    allowlist='0123456789,.$MKBXМКВХ', 
                    decoder='beamsearch',
                    beamWidth=15,                    
                    # --- ИСПРАВЛЕНИЕ ОШИБОК ---
                    text_threshold=0.25,  # Резко снижаем порог уверенности. Теперь детектор 
                                          # зафиксирует узкую запятую, даже если на ней мало пикселей.
                                          
                    link_threshold=0.25,  # По умолчанию 0.4. Снижаем порог связывания. Это увеличивает 
                                          # "длину прыжка" детектора. Он легко перешагнет через широкие 
                                          # пустые карманы фона вокруг узкой запятой и склеит строку.
                                          
                    low_text=0.4          # Оставляем стандартным для стабильности самих цифр.
                                          )

                if result:
                    # Извлекаем сырой текст и уверенность модели из последнего распознанного блока
                    # EasyOCR обычно отдает всю строку одним блоком, если мы её склеили
                    _, _, confidence = result[-1] 
                    raw_text = "".join([res[1] for res in result]).strip()
                    logger.log("SUBTRACE", f" {raw_text}, {confidence}")
                    # --- ЭТАП 1: УНИФИКАЦИЯ БУКВ ---
                    # Если модель смогла нащупать буквенную геометрию, приводим к латинице
                    if raw_text.endswith('K') or raw_text.endswith('К') or raw_text.endswith('X') or raw_text.endswith('Х'):
                        raw_text = raw_text[:-1] + 'K'

                    # --- ЭТАП 2: АНАЛИЗ ГАЛЛЮЦИНАЦИЙ НА КОНЦЕ СТРОКИ ---
                    # Если строка всё еще заканчивается на 1 или 0, но при этом:
                    # 1. В строке есть запятая или точка (значит это дробное число тысяч/миллионов)
                    # 2. Уверенность модели подозрительно низкая (нейросеть сомневается, что это реальная цифра)
                    if (raw_text.endswith('1') or raw_text.endswith('0')) and (',' in raw_text or '.' in raw_text):
                        # Порог уверенности 0.75 (75%). Если модель уверена меньше, 
                        # значит она пытается "натянуть" пиксели деформированной буквы K на цифру 1 или 0
                        if confidence < 0.75:
                            raw_text = raw_text[:-1] + 'K'
                            
                else:
                    raw_text = ""

                return raw_text

            result3 = PrepareAndUse(Screenshot_work3)
            result4 = PrepareAndUse(Screenshot_work4)

            def IntToGameE (IntToStr):
                if IntToStr is None:
                    return "None"
                if IntToStr<1000:
                    return str(IntToStr)
                elif IntToStr<1000000:
                    return str(IntToStr / 1000)+"K"
                elif IntToStr<1000000000:
                    return str(IntToStr / 1000000)+"M"
                elif IntToStr<1000000000000:
                    return str(IntToStr / 1000000000)+"B"
                else:
                    return str(IntToStr)
           
            WaveNumber = text_to_number(result, 1)
            Money = text_to_number(result2, 3)
            Price1 = text_to_number(result3, 2)
            Price2 = text_to_number(result4, 2)
            TimeWaveRead = datetime.datetime.now()
            
            if WaveNumber is None:
                Delay = random.gauss(10, 2)
            elif WaveNumber < 1000:
                Delay = random.gauss(4.5, 2)
            elif WaveNumber > 9000:
                Delay = random.gauss(10, 2)
            else:
                Delay = random.gauss(100, 40)
            DelayBetweenWaveRead = datetime.timedelta(seconds=Delay)
            logger.log("SUBTRACE", f"Номер волны: {WaveNumber}, пауза до следующего чтения: {Delay:.2f} секунд, деньги: {IntToGameE(Money)}, цена1 {IntToGameE(Price1)}, цена2 {IntToGameE(Price2)}")
            
            if WaveNumber is not None and WaveNumber < 1000 and Money is not None:
                PriceGap = 200000 # разница в деньгах необходимая для работы процента на максимум                
                if Price1 is  None and Price2 is None:
                    continue
                elif Price1 is not None and Price2 is None:
                    MinPrice = Price1
                    LowerPrice = 1
                elif Price1 is None and Price2 is not None:
                    MinPrice = Price2
                    LowerPrice = 2
                # здесь я глядя на цены и деньги буду решать стоит ли качаться
                elif Price1 >= Price2:
                    MinPrice = Price2
                    LowerPrice = 2
                else:
                    MinPrice = Price1
                    LowerPrice = 1

                if Money - MinPrice > PriceGap:
                    DelayBetweenWaveRead = datetime.timedelta(seconds=0.01)

                    if LowerPrice == 1:
                        MediumClick ((337,584),WindowVisible,active_windowXY)
                    else:
                        MediumClick ((146,668),WindowVisible,active_windowXY)




    # мне нужен некоторый Центр Управления, который будет выдавать решения по поиску того и сего и заодно делать паузы мезжу поисками, а то комп вытягивает, но всё равно нерациональная нагрузка.
    # что ЦУ делтаь будет 
    # 1. Пауза 10 минут с момента нахождения последнего рекламного баннера (в течение этих 10 минут поиск должен делаться очень редко)
    # 2. Поуза 30 минут с момента нахождения последнего блока 2 кристалла (в течение этих 30 минут поиск должен делаться очень-очень редко но разусными периодами, секунд эдак по 5-7)
    # 3. Управление перезапуском раунда ... а то я более или менее наладил, но теоретически можно улучшать (на основе нового кода), а во вторых чтобы всё было в одном месте
    # 4. Более продвинутые функции, игры в зависимости от номера вонлы
    # 4. А. Прокачка пропусков в начале раунда.
    # 4. Б. Включение/выключение сетапов карт и УО в конце раунда (в зависимости от номера волны) 
    # 4. В. Период чтения нормера волны в зависимости от уже прочтенного номера волны. (в начале раунда чистаю часто, в серединк очень редко, в конце почаще)

    # 1. если только что нашли... то повторить поиск, вдруг что-то не прожалось (10-20 сек), то есть неогранниченный
    # 2. Если не 1, но меньше 10 минут, то поиск раз в 100 сек
    # 3. Если больше 10 минут, то поиск раз в 5-10 секунд
    # 4. Если больше 12 минут, то поиск неограниченный
    if (FoundCounterAd > 0) or (CurrentTime - FoundAdTime < delta10s):
        NextAdSearchTime = CurrentTime # если что-то недавно находили ищем жестко
    if (CurrentTime > NextAdSearchTime):
        if (CurrentTime - FoundAdTime > delta12m):
            # Если давно ничго не находили, то ищем без ограничений
            NextAdSearchTime = CurrentTime 
        elif (CurrentTime - FoundAdTime > delta10m):
            NextAdSearchTime = CurrentTime + datetime.timedelta(seconds=random.gauss(10, 3))
        elif (CurrentTime - FoundAdTime > delta10s):
            NextAdSearchTime = CurrentTime + datetime.timedelta(seconds=random.gauss(100, 30))
            NextAdSearchTime = min(NextAdSearchTime, CurrentTime + delta10s) 
    # с блоком приметно аналогчино рекламному блоку, только периоды времени побольше и время поиска побольше не один рвз, а секунды эдак 4
    if (FoundCounterBlock> 0) or (CurrentTime - FoundBlockTime < delta30s):
        NextBlockSearchTime = CurrentTime # если что-то недавно находили ищем жестко
    if (CurrentTime > NextBlockSearchTime):
        if (CurrentTime - FoundBlockTime > datetime.timedelta(minutes=33)):
            NextBlockSearchTime = CurrentTime
        if (CurrentTime - NextBlockSearchTime) > datetime.timedelta(seconds=4):
            if (CurrentTime - FoundBlockTime) > delta30m:
                NextBlockSearchTime = CurrentTime + datetime.timedelta(seconds=random.gauss(20, 3))
            elif (CurrentTime - FoundBlockTime) > delta30s:
                NextBlockSearchTime = CurrentTime + datetime.timedelta(seconds=random.gauss(100, 30))
                NextBlockSearchTime = min(NextBlockSearchTime, CurrentTime + delta30s) 
    # а вот с окончанием раунда надо учитывать поиск волны, если оно левое тоже использовать как признак (а для этого надо написать логику чтения номера волны)
    if (CurrentTime - FoundFinalTime) > delta10m:
        NeedLookForFinal = True


scanner.cleanup() # чисто уборка на всякий пожарный случай