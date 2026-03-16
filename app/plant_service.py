# ============================================================
# >>> FILE: app/plant_service.py
# ============================================================
"""
Сервис для работы с картинками растений
"""
import logging
import re
import json
from pathlib import Path
from typing import Optional, Any
from dataclasses import dataclass

from .config import get_config

logger = logging.getLogger(__name__)


@dataclass
class PlantInfo:
    """Информация о растении"""
    identifier: str  # art_100_p330
    article_id: str  # art_100 (номер статьи - уникальный для картинки)
    image_path: str  # URL пути к картинке
    name: Optional[str]  # Название из txt файла


@dataclass
class SourceReference:
    """Ссылка на источник для отображения"""
    article_id: str  # art_8
    image_path: str
    plant_names: list[str]  # Может быть несколько растений в одной статье
    citation_numbers: list[int]  # Номера цитат [1], [2], etc


class PlantService:
    """Сервис для работы с растениями"""

    def __init__(self):
        self.config = get_config()
        self.images_dir = Path(self.config.plants.images_dir)
        # Паттерн для полного идентификатора (art_8_p113)
        self.source_pattern = re.compile(self.config.plants.source_pattern)
        # Паттерн для извлечения номера статьи (art_8)
        self.article_pattern = re.compile(r'(art_\d+)')
        # Паттерн для извлечения названия растения из документа
        self.plant_name_pattern = re.compile(
            r'название растения:\s*(.+?)(?:\n|$)',
            re.IGNORECASE
        )

    def _extract_article_id(self, identifier: str) -> str:
        """Извлекает номер статьи из идентификатора (art_8_p113 -> art_8)"""
        match = self.article_pattern.search(identifier)
        return match.group(1) if match else identifier

    def _extract_plant_name_from_document(self, document_text: str) -> Optional[str]:
        """
        Извлекает название растения из текста документа.

        Формат документа: "название растения: Арника горная - Arnica montana L.; ..."
        """
        if not document_text or not isinstance(document_text, str):
            return None

        match = self.plant_name_pattern.search(document_text)
        if match:
            raw_name = match.group(1).strip()
            # Очищаем от лишних точек в конце
            raw_name = raw_name.rstrip('.')
            # Если название слишком длинное (несколько растений), берём разумную часть
            if len(raw_name) > 150:
                # Обрезаем до первой точки с запятой или первого растения
                parts = raw_name.split(';')
                if len(parts) > 1:
                    # Берём все части, но ограничиваем
                    raw_name = '; '.join(p.strip() for p in parts[:3])
                    if len(parts) > 3:
                        raw_name += ' и др.'
            return raw_name
        return None

    def _extract_plant_ids_from_metadata(self, metadata: list, filter_citations: Optional[set[int]] = None) -> list[
        tuple[int, str]]:
        """
        Извлекает пары (citation_index, plant_id) из metadata.

        Args:
            metadata: Список метаданных из sources
            filter_citations: Если указано, возвращает только эти номера цитат
        """
        results = []

        for idx, item in enumerate(metadata):
            if not isinstance(item, dict):
                continue

            citation_idx = idx + 1  # 1-based

            # Фильтруем по использованным цитатам если указано
            if filter_citations is not None and citation_idx not in filter_citations:
                continue

            for key in ('source', 'name'):
                source_str = item.get(key, '')
                if isinstance(source_str, str):
                    match = self.source_pattern.search(source_str)
                    if match:
                        results.append((citation_idx, match.group(1)))
                        break

        return results

    def _extract_string_from_source(self, source: Any) -> str:
        """Безопасно извлекает строку из source любого формата."""
        if isinstance(source, str):
            return source

        if isinstance(source, dict):
            metadata = source.get('metadata')
            if isinstance(metadata, list):
                for item in metadata:
                    if isinstance(item, dict):
                        for key in ('source', 'name'):
                            val = item.get(key)
                            if isinstance(val, str) and val:
                                return val

            for key in ("source", "name", "filename", "title", "url"):
                val = source.get(key)
                if isinstance(val, str) and val:
                    return val

            try:
                return json.dumps(source, ensure_ascii=False)
            except (TypeError, ValueError):
                return str(source)

        if isinstance(source, list):
            try:
                return json.dumps(source, ensure_ascii=False)
            except (TypeError, ValueError):
                return str(source)

        return str(source)

    def extract_plant_ids_from_sources(self, sources: list, filter_citations: Optional[set[int]] = None) -> set[str]:
        """
        Извлекает идентификаторы растений из sources.

        Args:
            sources: Список источников
            filter_citations: Если указано, фильтрует только по этим номерам цитат
        """
        plant_ids = set()

        if not isinstance(sources, (list, tuple)):
            sources = [sources] if sources else []

        for source in sources:
            if isinstance(source, dict):
                metadata = source.get('metadata')
                if isinstance(metadata, list):
                    for _, plant_id in self._extract_plant_ids_from_metadata(metadata, filter_citations):
                        plant_ids.add(plant_id)
                    continue

            source_str = self._extract_string_from_source(source)
            match = self.source_pattern.search(source_str)
            if match:
                plant_ids.add(match.group(1))

        return plant_ids

    def get_plant_info(self, plant_id: str) -> Optional[PlantInfo]:
        """Получает информацию о растении по идентификатору"""
        image_filename = f"{plant_id}{self.config.plants.image_extension}"
        image_path = self.images_dir / image_filename
        article_id = self._extract_article_id(plant_id)

        if not image_path.exists():
            logger.warning(f"Не найден файл {image_path}, используем заглушку")
            return PlantInfo(
                identifier=plant_id,
                article_id=article_id,
                image_path=f"/static/images/plants/{self.config.plants.fallback_image}",
                name=None
            )

        name = None
        name_file = self.images_dir / f"{plant_id}{self.config.plants.name_extension}"
        if name_file.exists():
            try:
                name = name_file.read_text(encoding='utf-8').strip()
            except Exception:
                pass

        return PlantInfo(
            identifier=plant_id,
            article_id=article_id,
            image_path=f"/static/images/plants/{image_filename}",
            name=name
        )

    def get_plants_from_sources(self, sources: list, filter_citations: Optional[set[int]] = None) -> list[PlantInfo]:
        """Получает список информации о растениях из sources"""
        plant_ids = self.extract_plant_ids_from_sources(sources, filter_citations)
        plants = []

        for plant_id in plant_ids:
            info = self.get_plant_info(plant_id)
            if info:
                plants.append(info)

        return plants

    def build_source_references(self, sources: list, used_citations: Optional[set[int]] = None) -> list[
        SourceReference]:
        """
        Строит список уникальных источников (по статьям) с номерами цитат.
        Одна статья = одна картинка, но может включать несколько растений.

        Args:
            sources: Список источников из API
            used_citations: Множество номеров цитат, использованных в тексте.
                           Если None, включает все источники.
        """
        # article_id -> {image_path, plant_names, citation_numbers}
        articles: dict[str, dict] = {}

        for source in sources:
            if isinstance(source, dict):
                metadata = source.get('metadata')
                documents = source.get('document', [])

                if isinstance(metadata, list):
                    # Передаём фильтр цитат
                    for citation_idx, plant_id in self._extract_plant_ids_from_metadata(metadata, used_citations):
                        plant_info = self.get_plant_info(plant_id)
                        if not plant_info:
                            continue

                        article_id = plant_info.article_id

                        if article_id not in articles:
                            articles[article_id] = {
                                'image_path': plant_info.image_path,
                                'plant_names': [],
                                'citation_numbers': []
                            }

                        if citation_idx not in articles[article_id]['citation_numbers']:
                            articles[article_id]['citation_numbers'].append(citation_idx)

                        # Извлекаем название из document по индексу цитаты
                        plant_name = None
                        doc_idx = citation_idx - 1  # citation_idx 1-based, documents 0-based
                        if isinstance(documents, list) and 0 <= doc_idx < len(documents):
                            plant_name = self._extract_plant_name_from_document(documents[doc_idx])

                        # Fallback на name из txt файла
                        if not plant_name and plant_info.name:
                            plant_name = plant_info.name

                        # Добавляем название если его ещё нет
                        if plant_name and plant_name not in articles[article_id]['plant_names']:
                            articles[article_id]['plant_names'].append(plant_name)

        # Сортируем по минимальному номеру цитаты
        sorted_articles = sorted(
            articles.items(),
            key=lambda x: min(x[1]['citation_numbers']) if x[1]['citation_numbers'] else 999
        )

        return [
            SourceReference(
                article_id=article_id,
                image_path=data['image_path'],
                plant_names=data['plant_names'],
                citation_numbers=sorted(data['citation_numbers'])
            )
            for article_id, data in sorted_articles
        ]

    def build_citation_map(self, sources: list, used_citations: Optional[set[int]] = None) -> dict[int, PlantInfo]:
        """
        Строит маппинг citation_index -> PlantInfo
        для удаления [N] из текста
        """
        citation_map = {}

        for source in sources:
            if isinstance(source, dict):
                metadata = source.get('metadata')
                if isinstance(metadata, list):
                    for citation_idx, plant_id in self._extract_plant_ids_from_metadata(metadata, used_citations):
                        if citation_idx not in citation_map:
                            info = self.get_plant_info(plant_id)
                            if info:
                                citation_map[citation_idx] = info

        return citation_map

    def get_all_plants(self) -> list[PlantInfo]:
        """Получает список всех доступных растений"""
        plants = []

        if not self.images_dir.exists():
            return plants

        for image_file in self.images_dir.glob(f"*{self.config.plants.image_extension}"):
            plant_id = image_file.stem

            if self.source_pattern.match(plant_id):
                info = self.get_plant_info(plant_id)
                if info:
                    plants.append(info)

        return sorted(plants, key=lambda p: p.name or p.identifier)


# Singleton
_plant_service: Optional[PlantService] = None


def get_plant_service() -> PlantService:
    global _plant_service
    if _plant_service is None:
        _plant_service = PlantService()
    return _plant_service
