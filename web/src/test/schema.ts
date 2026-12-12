import type { SchemaVertical } from '../schema/tipos';
import bruto from './fixtures/schema-imoveis.json';

/**
 * Schema real de `GET /verticais/imoveis/schema` (`ParamsImoveis.model_json_schema()`),
 * extraído com:
 *
 *   uv run python -c "import json,sys; from scraper_imoveis.params import ParamsImoveis as P; \
 *     open(sys.argv[1],'w',encoding='utf-8',newline='\n').write( \
 *     json.dumps(P.model_json_schema(), ensure_ascii=False, indent=2)+'\n')" \
 *     web/src/test/fixtures/schema-imoveis.json
 */
export const SCHEMA_IMOVEIS = bruto as unknown as SchemaVertical;
