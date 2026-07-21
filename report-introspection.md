========================================================================
  Shopify Admin API Introspection — Product Schema Report
  Store: test-store-sicheen.myshopify.com  |  API: 2024-10
========================================================================

📡 Fetching full GraphQL schema...
✅ Schema received.

🔍 Extracting fields...

📡 Fetching metafield definitions...

────────────────────────────────────────────────────────────────────────
📋  FIELD REPORT
────────────────────────────────────────────────────────────────────────

### Product Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `bundleComponents` | `ProductBundleComponentConnection!` | static (embed) | A list of [components](https://shopify.dev/docs/apps/build/product-merchandising/bundles/add-product |
| 📄 `category` | `TaxonomyCategory` | static (embed) | The category of a product
from [Shopify's Standard Product Taxonomy](https://shopify.github.io/produ |
| 📄 `collections` | `CollectionConnection!` | static (embed) | A list of [collections](https://shopify.dev/docs/api/admin-graphql/latest/objects/Collection)
that i |
| 📄 `combinedListing` | `CombinedListing` | static (embed) | A special product type that combines separate products from a store into a single product listing.
[ |
| 📄 `combinedListingRole` | `CombinedListingsRole` | static (embed) | The [role of the product](https://shopify.dev/docs/apps/build/product-merchandising/combined-listing |
| 📄 `contextualPricing` | `ProductContextualPricing!` | static (embed) | The pricing that applies to a customer in a specific context. For example, a price might vary depend |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time when the product was created. |
| 📄 `defaultCursor` | `String!` | static (embed) | A default [cursor](https://shopify.dev/api/usage/pagination-graphql) that returns the single next re |
| 📄 `description` | `String!` | static (embed) | A single-line description of the product,
with [HTML tags](https://developer.mozilla.org/en-US/docs/ |
| 📄 `descriptionHtml` | `HTML!` | static (embed) | The description of the product, with
HTML tags. For example, the description might include
bold `<st |
| 📄 `events` | `EventConnection!` | static (embed) | The paginated list of events associated with the host subject. |
| 📄 `featuredMedia` | `Media` | static (embed) | The featured [media](https://shopify.dev/docs/apps/build/online-store/product-media)
associated with |
| 📄 `feedback` | `ResourceFeedback` | static (embed) | The information that lets merchants know what steps they need to take
to make sure that the app is s |
| 📄 `giftCardTemplateSuffix` | `String` | static (embed) | The [theme template](https://shopify.dev/docs/storefronts/themes/architecture/templates) that's used |
| 📄 `handle` | `String!` | static (embed) | A unique, human-readable string of the product's title. A handle can contain letters, hyphens (`-`), |
| 📄 `hasOnlyDefaultVariant` | `Boolean!` | static (embed) | Whether the product has only a single variant with the default option and value. |
| 📄 `hasVariantsThatRequiresComponents` | `Boolean!` | static (embed) | Whether at least one of the product variants requires
[bundle components](https://shopify.dev/docs/a |
| 📄 `inCollection` | `Boolean!` | static (embed) | Whether the product
is in a specified
[collection](https://shopify.dev/docs/api/admin-graphql/latest |
| 📄 `isGiftCard` | `Boolean!` | static (embed) | Whether the product is a gift card. |
| 📄 `media` | `MediaConnection!` | static (embed) | The [media](https://shopify.dev/docs/apps/build/online-store/product-media) associated with the prod |
| 📄 `mediaCount` | `Count` | static (embed) | The total count of [media](https://shopify.dev/docs/apps/build/online-store/product-media)
that's as |
| 📄 `metafield` | `Metafield` | static (embed) | A [custom field](https://shopify.dev/docs/apps/build/custom-data),
including its `namespace` and `ke |
| 📄 `metafields` | `MetafieldConnection!` | static (embed) | A list of [custom fields](https://shopify.dev/docs/apps/build/custom-data)
that a merchant associate |
| 📄 `onlineStorePreviewUrl` | `URL` | static (embed) | The [preview URL](https://help.shopify.com/manual/online-store/setting-up#preview-your-store) for th |
| 📄 `onlineStoreUrl` | `URL` | static (embed) | The product's URL on the online store.
If `null`, then the product isn't published to the online sto |
| 📄 `options` | `[ProductOption!]!` | static (embed) | A list of product options. The limit is defined by the
[shop's resource limits for product options]( |
| 📄 `productComponents` | `ProductComponentTypeConnection!` | static (embed) | A list of products that contain at least one variant associated with
at least one of the current pro |
| 📄 `productComponentsCount` | `Count` | static (embed) | A count of unique products that contain at least one variant associated with
at least one of the cur |
| 📄 `productParents` | `ProductConnection!` | static (embed) | A list of products that has a variant that contains any of this product's variants as a component. |
| 📄 `productType` | `String!` | static (embed) | The [product type](https://help.shopify.com/manual/products/details/product-type)
that merchants def |
| 📄 `publishedAt` | `DateTime` | static (embed) | The date and time when the product was published to the online store. |
| 📄 `publishedInContext` | `Boolean!` | static (embed) | Whether the product is published for a customer only in a specified context. For example, a product  |
| 📄 `publishedOnPublication` | `Boolean!` | static (embed) | Whether the resource is published to a specified
[publication](https://shopify.dev/docs/api/admin-gr |
| 📄 `requiresSellingPlan` | `Boolean!` | static (embed) | Whether the product can only be purchased with
a [selling plan](https://shopify.dev/docs/apps/build/ |
| 📄 `resourcePublications` | `ResourcePublicationConnection!` | static (embed) | The list of resources that are published to a
[publication](https://shopify.dev/docs/api/admin-graph |
| 📄 `resourcePublicationsCount` | `Count` | static (embed) | The total number of
[publications](https://shopify.dev/docs/api/admin-graphql/latest/objects/Publica |
| 📄 `resourcePublicationsV2` | `ResourcePublicationV2Connection!` | static (embed) | The list of resources that are either published or staged to be published to a
[publication](https:/ |
| 📄 `restrictedForResource` | `RestrictedForResource` | static (embed) | Whether the merchant can make changes to the product when they
[edit the order](https://shopify.dev/ |
| 📄 `sellingPlanGroups` | `SellingPlanGroupConnection!` | static (embed) | A list of all [selling plan groups](https://shopify.dev/docs/apps/build/purchase-options/subscriptio |
| 📄 `sellingPlanGroupsCount` | `Count` | static (embed) | A count of [selling plan groups](https://shopify.dev/docs/apps/build/purchase-options/subscriptions/ |
| 📄 `seo` | `SEO!` | static (embed) | The [SEO title and description](https://help.shopify.com/manual/promoting-marketing/seo/adding-keywo |
| 📄 `status` | `ProductStatus!` | static (embed) | The [product status](https://help.shopify.com/manual/products/details/product-details-page#product-s |
| 📄 `tags` | `[String!]!` | static (embed) | A comma-separated list of searchable keywords that are
associated with the product. For example, a m |
| 📄 `templateSuffix` | `String` | static (embed) | The [theme template](https://shopify.dev/docs/storefronts/themes/architecture/templates) that's used |
| 📄 `title` | `String!` | static (embed) | The name for the product that displays to customers. The title is used to construct the product's ha |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 📄 `unpublishedPublications` | `PublicationConnection!` | static (embed) | The list of [publications](https://shopify.dev/docs/api/admin-graphql/latest/objects/Publication)
th |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time when the product was last modified.
A product's `updatedAt` value can change for d |
| 📄 `variants` | `ProductVariantConnection!` | static (embed) | A list of [variants](https://shopify.dev/docs/api/admin-graphql/latest/objects/ProductVariant) assoc |
| 📄 `variantsCount` | `Count` | static (embed) | The number of [variants](https://shopify.dev/docs/api/admin-graphql/latest/objects/ProductVariant)
t |
| 📄 `vendor` | `String!` | static (embed) | The name of the product's vendor. |
| ⚡ `availablePublicationsCount` | `Count` | volatile (live fetch) | The number of
[publications](https://shopify.dev/docs/api/admin-graphql/latest/objects/Publication)
 |
| ⚡ `compareAtPriceRange` | `ProductCompareAtPriceRange` | volatile (live fetch) | The [compare-at price range](https://help.shopify.com/manual/products/details/product-pricing/sale-p |
| ⚡ `hasOutOfStockVariants` | `Boolean!` | volatile (live fetch) | Whether the product has variants that are out of stock. |
| ⚡ `priceRangeV2` | `ProductPriceRangeV2!` | volatile (live fetch) | The minimum and maximum prices of a product, expressed in decimal numbers.
For example, if the produ |
| ⚡ `totalInventory` | `Int!` | volatile (live fetch) | The quantity of inventory that's in stock. |
| ⚡ `tracksInventory` | `Boolean!` | volatile (live fetch) | Whether [inventory tracking](https://help.shopify.com/manual/products/inventory/getting-started-with |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |
| 🔑 `legacyResourceId` | `UnsignedInt64!` | identifier (join key) | The ID of the corresponding resource in the REST Admin API. |

### ProductVariant Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `contextualPricing` | `ProductVariantContextualPricing!` | static (embed) | The pricing that applies for a customer in a given context. As of API version 2025-04, only active m |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time when the variant was created. |
| 📄 `defaultCursor` | `String!` | static (embed) | A default [cursor](https://shopify.dev/api/usage/pagination-graphql) that returns the single next re |
| 📄 `deliveryProfile` | `DeliveryProfile` | static (embed) | The [delivery profile](https://shopify.dev/api/admin-graphql/latest/objects/DeliveryProfile) for the |
| 📄 `displayName` | `String!` | static (embed) | Display name of the variant, based on product's title + variant's title. |
| 📄 `events` | `EventConnection!` | static (embed) | The paginated list of events associated with the host subject. |
| 📄 `media` | `MediaConnection!` | static (embed) | The media associated with the product variant. |
| 📄 `metafield` | `Metafield` | static (embed) | A [custom field](https://shopify.dev/docs/apps/build/custom-data),
including its `namespace` and `ke |
| 📄 `metafields` | `MetafieldConnection!` | static (embed) | A list of [custom fields](https://shopify.dev/docs/apps/build/custom-data)
that a merchant associate |
| 📄 `position` | `Int!` | static (embed) | The order of the product variant in the list of product variants. The first position in the list is  |
| 📄 `product` | `Product!` | static (embed) | The product that this variant belongs to. |
| 📄 `productParents` | `ProductConnection!` | static (embed) | A list of products that have product variants that contain this variant as a product component. |
| 📄 `productVariantComponents` | `ProductVariantComponentConnection!` | static (embed) | A list of the product variant components. |
| 📄 `requiresComponents` | `Boolean!` | static (embed) | Whether a product variant requires components. The default value is `false`.
If `true`, then the pro |
| 📄 `selectedOptions` | `[SelectedOption!]!` | static (embed) | List of product options applied to the variant. |
| 📄 `sellingPlanGroups` | `SellingPlanGroupConnection!` | static (embed) | A list of all selling plan groups defined in the current shop associated with the product variant. |
| 📄 `sellingPlanGroupsCount` | `Count` | static (embed) | Count of selling plan groups associated with the product variant. |
| 📄 `taxable` | `Boolean!` | static (embed) | Whether a tax is charged when the product variant is sold. |
| 📄 `title` | `String!` | static (embed) | The title of the product variant. |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time (ISO 8601 format) when the product variant was last modified. |
| ⚡ `availableForSale` | `Boolean!` | volatile (live fetch) | Whether the product variant is available for sale. |
| ⚡ `compareAtPrice` | `Money` | volatile (live fetch) | The compare-at price of the variant in the default shop currency. |
| ⚡ `inventoryItem` | `InventoryItem!` | volatile (live fetch) | The inventory item, which is used to query for inventory information. |
| ⚡ `inventoryPolicy` | `ProductVariantInventoryPolicy!` | volatile (live fetch) | Whether customers are allowed to place an order for the product variant when it's out of stock. |
| ⚡ `inventoryQuantity` | `Int` | volatile (live fetch) | The total sellable quantity of the variant. |
| ⚡ `price` | `Money!` | volatile (live fetch) | The price of the product variant in the default shop currency. |
| ⚡ `sellableOnlineQuantity` | `Int!` | volatile (live fetch) | The total sellable quantity of the variant for online channels.
This doesn't represent the total ava |
| ⚡ `showUnitPrice` | `Boolean!` | volatile (live fetch) | Whether to show the unit price for this product variant. |
| ⚡ `unitPrice` | `MoneyV2` | volatile (live fetch) | The unit price value for the variant based on the variant measurement. |
| ⚡ `unitPriceMeasurement` | `UnitPriceMeasurement` | volatile (live fetch) | The unit price measurement for the variant. |
| 🔑 `barcode` | `String` | identifier (join key) | The value of the barcode associated with the product. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |
| 🔑 `legacyResourceId` | `UnsignedInt64!` | identifier (join key) | The ID of the corresponding resource in the REST Admin API. |
| 🔑 `sku` | `String` | identifier (join key) | A case-sensitive identifier for the product variant in the shop.
Required in order to connect to a f |

### InventoryItem Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `countryCodeOfOrigin` | `CountryCode` | static (embed) | The ISO 3166-1 alpha-2 country code of where the item originated from. |
| 📄 `countryHarmonizedSystemCodes` | `CountryHarmonizedSystemCodeConnection!` | static (embed) | A list of country specific harmonized system codes. |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time when the inventory item was created. |
| 📄 `duplicateSkuCount` | `Int!` | static (embed) | The number of inventory items that share the same SKU with this item. |
| 📄 `harmonizedSystemCode` | `String` | static (embed) | The harmonized system code of the item. This must be a number between 6 and 13 digits. |
| 📄 `locationsCount` | `Count` | static (embed) | The number of locations where this inventory item is stocked. |
| 📄 `measurement` | `InventoryItemMeasurement!` | static (embed) | The packaging dimensions of the inventory item. |
| 📄 `provinceCodeOfOrigin` | `String` | static (embed) | The ISO 3166-2 alpha-2 province code of where the item originated from. |
| 📄 `requiresShipping` | `Boolean!` | static (embed) | Whether the inventory item requires shipping. |
| 📄 `tracked` | `Boolean!` | static (embed) | Whether inventory levels are tracked for the item. |
| 📄 `trackedEditable` | `EditableProperty!` | static (embed) | Whether the value of the `tracked` field for the inventory item can be changed. |
| 📄 `unitCost` | `MoneyV2` | static (embed) | Unit cost associated with the inventory item. Note: the user must have "View product costs" permissi |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time when the inventory item was updated. |
| 📄 `variant` | `ProductVariant!` | static (embed) | The variant that owns this inventory item. |
| ⚡ `inventoryHistoryUrl` | `URL` | volatile (live fetch) | The URL that points to the inventory history for the item. |
| ⚡ `inventoryLevel` | `InventoryLevel` | volatile (live fetch) | The inventory item's quantities at the specified location. |
| ⚡ `inventoryLevels` | `InventoryLevelConnection!` | volatile (live fetch) | A list of the inventory item's quantities for each location that the inventory item can be stocked a |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |
| 🔑 `legacyResourceId` | `UnsignedInt64!` | identifier (join key) | The ID of the corresponding resource in the REST Admin API. |
| 🔑 `sku` | `String` | identifier (join key) | Inventory item SKU. Case-sensitive string. |

### InventoryLevel Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `canDeactivate` | `Boolean!` | static (embed) | Whether the inventory items associated with the inventory level can be deactivated. |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time when the inventory level was created. |
| 📄 `deactivationAlert` | `String` | static (embed) | Describes either the impact of deactivating the inventory level, or why the inventory level can't be |
| 📄 `item` | `InventoryItem!` | static (embed) | Inventory item associated with the inventory level. |
| 📄 `location` | `Location!` | static (embed) | The location associated with the inventory level. |
| 📄 `quantities` | `[InventoryQuantity!]!` | static (embed) | The quantity of an inventory item at a specific location, for a quantity
[name](https://shopify.dev/ |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time when the inventory level was updated. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |

### Image / MediaImage Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `alt` | `String` | static (embed) | A word or phrase to share the nature or contents of a media. |
| 📄 `altText` | `String` | static (embed) | A word or phrase to share the nature or contents of an image. |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time ([ISO 8601 format](http://en.wikipedia.org/wiki/ISO_8601)) when the file was creat |
| 📄 `fileErrors` | `[FileError!]!` | static (embed) | Any errors that have occurred on the file. |
| 📄 `fileStatus` | `FileStatus!` | static (embed) | The status of the file. |
| 📄 `height` | `Int` | static (embed) | The original height of the image in pixels. Returns `null` if the image isn't hosted by Shopify. |
| 📄 `image` | `Image` | static (embed) | The image for the media. Returns `null` until `status` is `READY`. |
| 📄 `mediaContentType` | `MediaContentType!` | static (embed) | The media content type. |
| 📄 `mediaErrors` | `[MediaError!]!` | static (embed) | Any errors which have occurred on the media. |
| 📄 `mediaWarnings` | `[MediaWarning!]!` | static (embed) | The warnings attached to the media. |
| 📄 `metafield` | `Metafield` | static (embed) | A [custom field](https://shopify.dev/docs/apps/build/custom-data),
including its `namespace` and `ke |
| 📄 `metafields` | `MetafieldConnection!` | static (embed) | A list of [custom fields](https://shopify.dev/docs/apps/build/custom-data)
that a merchant associate |
| 📄 `mimeType` | `String` | static (embed) | The MIME type of the image. |
| 📄 `originalSource` | `MediaImageOriginalSource` | static (embed) | The original source of the image. |
| 📄 `preview` | `MediaPreviewImage` | static (embed) | The preview image for the media. |
| 📄 `status` | `MediaStatus!` | static (embed) | Current status of the media. |
| 📄 `thumbhash` | `String` | static (embed) | The ThumbHash of the image.

Useful to display placeholder images while the original image is loadin |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time ([ISO 8601 format](http://en.wikipedia.org/wiki/ISO_8601)) when the file was last  |
| 📄 `url` | `URL!` | static (embed) | The location of the image as a URL.

If no transform options are specified, then the original image  |
| 📄 `width` | `Int` | static (embed) | The original width of the image in pixels. Returns `null` if the image isn't hosted by Shopify. |
| 🔑 `id` | `ID` | identifier (join key) | A unique ID for the image. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |

### Media/Image Connection Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `edges` | `[ImageEdge!]!` | static (embed) | The connection between the node and its parent. Each edge contains a minimum of the edge's cursor an |
| 📄 `edges` | `[MediaEdge!]!` | static (embed) | The connection between the node and its parent. Each edge contains a minimum of the edge's cursor an |
| 📄 `nodes` | `[Image!]!` | static (embed) | A list of nodes that are contained in ImageEdge. You can fetch data about an individual node, or you |
| 📄 `nodes` | `[Media!]!` | static (embed) | A list of nodes that are contained in MediaEdge. You can fetch data about an individual node, or you |
| 📄 `pageInfo` | `PageInfo!` | static (embed) | An object that’s used to retrieve [cursor information](https://shopify.dev/api/usage/pagination-grap |
| 📄 `pageInfo` | `PageInfo!` | static (embed) | An object that’s used to retrieve [cursor information](https://shopify.dev/api/usage/pagination-grap |

### Metafield Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `compareDigest` | `String!` | static (embed) | The data stored in the resource, represented as a digest. |
| 📄 `createdAt` | `DateTime!` | static (embed) | The date and time when the metafield was created. |
| 📄 `definition` | `MetafieldDefinition` | static (embed) | The metafield definition that the metafield belongs to, if any. |
| 📄 `jsonValue` | `JSON!` | static (embed) | The data stored in the metafield in JSON format. |
| 📄 `key` | `String!` | static (embed) | The unique identifier for the metafield within its namespace. |
| 📄 `namespace` | `String!` | static (embed) | The container for a group of metafields that the metafield is associated with. |
| 📄 `owner` | `HasMetafields!` | static (embed) | The resource that the metafield is attached to. |
| 📄 `ownerType` | `MetafieldOwnerType!` | static (embed) | The type of resource that the metafield is attached to. |
| 📄 `reference` | `MetafieldReference` | static (embed) | Returns a reference object if the metafield definition's type is a resource reference. |
| 📄 `references` | `MetafieldReferenceConnection` | static (embed) | A list of reference objects if the metafield's type is a resource reference list. |
| 📄 `type` | `String!` | static (embed) | The type of data that's stored in the metafield.
Refer to the list of [supported types](https://shop |
| 📄 `updatedAt` | `DateTime!` | static (embed) | The date and time when the metafield was updated. |
| 📄 `value` | `String!` | static (embed) | The data stored in the metafield. Always stored as a string, regardless of the metafield's type. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |
| 🔑 `legacyResourceId` | `UnsignedInt64!` | identifier (join key) | The ID of the corresponding resource in the REST Admin API. |

### SelectedOption Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `name` | `String!` | static (embed) | The product option’s name. |
| 📄 `optionValue` | `ProductOptionValue!` | static (embed) | The product option’s value object. |
| 📄 `value` | `String!` | static (embed) | The product option’s value. |

### ProductOption Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `linkedMetafield` | `LinkedMetafield` | static (embed) | The metafield identifier linked to this option. |
| 📄 `name` | `String!` | static (embed) | The product option’s name. |
| 📄 `optionValues` | `[ProductOptionValue!]!` | static (embed) | Similar to values, option_values returns all the corresponding option value objects to the product o |
| 📄 `position` | `Int!` | static (embed) | The product option's position. |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 📄 `values` | `[String!]!` | static (embed) | The corresponding value to the product option name. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |

### ProductOptionValue Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `hasVariants` | `Boolean!` | static (embed) | Whether the product option value has any linked variants. |
| 📄 `linkedMetafieldValue` | `String` | static (embed) | The value of the linked metafield. |
| 📄 `name` | `String!` | static (embed) | The name of the product option value. |
| 📄 `swatch` | `ProductOptionValueSwatch` | static (embed) | The swatch associated with the product option value. |
| 📄 `translations` | `[Translation!]!` | static (embed) | The published translations associated with the resource. |
| 🔑 `id` | `ID!` | identifier (join key) | A globally-unique ID. |

### SEO Fields

| Field | Type | Classification | Description |
|-------|------|---------------|-------------|
| 📄 `description` | `String` | static (embed) | SEO Description. |
| 📄 `title` | `String` | static (embed) | SEO Title. |

────────────────────────────────────────────────────────────────────────
📋  CUSTOM METAFIELD DEFINITIONS
────────────────────────────────────────────────────────────────────────

### Product Metafield Definitions

| Namespace | Key | Name | Type | Description |
|-----------|-----|------|------|-------------|
| shopify | `color-pattern` | Color | list.metaobject_reference | Defines the primary color or pattern, such as blue or striped |
| shopify | `firmness` | Firmness | list.metaobject_reference | Defines the level of firmness in items like furniture or mattresses, e.g. extra soft, firm |
| shopify | `mattress-features` | Mattress features | list.metaobject_reference | Highlights special characteristics of a mattress, such as hypoallergenic or cooling function |

### ProductVariant Metafield Definitions

_No custom metafield definitions found for ProductVariant._


========================================================================
  REPORT COMPLETE
  Legend:  📄 = static/descriptive (good for embeddings)
           ⚡ = volatile/live (fetch on demand—don't embed)
           🔑 = identifier (used as join keys)
========================================================================
